"""Trusted commerce service. All mutation checks live here, not in the model."""
import os, json, sqlite3, time, secrets, hashlib, math, hmac, re
from pathlib import Path
from contextlib import contextmanager
from typing import Literal
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/twiggy_genie_v1"
RESTAURANTS = {r["id"]:r for r in json.loads((DATA/"restaurants.json").read_text())}
DISHES = {d["id"]:d for d in json.loads((DATA/"dishes.json").read_text())}
CENTRES = {"Bengaluru":(12.9716,77.5946),"Mumbai":(19.076,72.8777),"Delhi":(28.6139,77.209),"Hyderabad":(17.385,78.4867),"Chennai":(13.0827,80.2707),"Pune":(18.5204,73.8567)}
DIETS = {"veg":{"veg"},"jain":{"veg"},"eggetarian":{"veg","egg"},"nonveg":{"veg","egg","nonveg"}}
STATUS = ["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]

class Profile(BaseModel):
    diet: Literal["veg","jain","eggetarian","nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list, max_length=30)
    city: str = "Bengaluru"
    budget: int = Field(default=500,gt=0,le=100000)
    address: str = Field(default="",max_length=500)
    lat: float | None = Field(default=None,ge=-90,le=90)
    lng: float | None = Field(default=None,ge=-180,le=180)

class RuleError(Exception): pass

def norm(a):
    a = re.sub(r"[ -]+","_",a.lower().strip())
    return {"peanuts":"peanut","groundnut":"peanut","groundnuts":"peanut","nuts":"tree_nut","tree_nuts":"tree_nut","milk":"dairy","eggs":"egg","prawn":"shellfish","prawns":"shellfish","shrimp":"shellfish","wheat":"gluten","soya":"soy"}.get(a,a)

def profile_data(p):
    p = Profile.model_validate(p).model_dump()
    city = next((c for c in CENTRES if c.lower()==p["city"].lower()),None)
    if not city: raise RuleError("Unsupported city")
    p["city"]=city
    p["allergens"]=sorted(set(map(norm,p["allergens"])))
    if (p["lat"] is None) != (p["lng"] is None): raise RuleError("Provide both latitude and longitude")
    return p

def db_path():
    return os.getenv("TWIGGY_DB",str(ROOT/"twiggy.sqlite3"))

@contextmanager
def db():
    c=sqlite3.connect(db_path(),timeout=15)
    c.row_factory=sqlite3.Row
    try:
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.commit()
    except Exception:
        c.rollback(); raise
    finally: c.close()

def init():
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,password TEXT,token_hash TEXT UNIQUE,profile TEXT NOT NULL,cart TEXT NOT NULL DEFAULT '{}', revision INTEGER NOT NULL DEFAULT 0)")
        c.execute("CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),revision INTEGER,expires REAL,high INTEGER)")
        c.execute("CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,user_id TEXT REFERENCES users(id),created REAL,details TEXT,cancelled INTEGER DEFAULT 0)")
        c.execute("CREATE INDEX IF NOT EXISTS orders_user ON orders(user_id)")
        c.execute("CREATE TABLE IF NOT EXISTS chat(user_id TEXT PRIMARY KEY REFERENCES users(id),state TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS restaurants(id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        c.execute("CREATE TABLE IF NOT EXISTS dishes(id TEXT PRIMARY KEY,restaurant_id TEXT REFERENCES restaurants(id),data TEXT NOT NULL)")
        c.executemany("INSERT OR IGNORE INTO restaurants VALUES(?,?)",[(r["id"],json.dumps(r)) for r in RESTAURANTS.values()])
        c.executemany("INSERT OR IGNORE INTO dishes VALUES(?,?,?)",[(d["id"],d["restaurant_id"],json.dumps(d)) for d in DISHES.values()])

def hash_token(t): return hashlib.sha256(t.encode()).hexdigest()
def password_hash(p,salt=None):
    salt=salt or secrets.token_hex(16)
    return salt+":"+hashlib.scrypt(p.encode(),salt=bytes.fromhex(salt),n=16384,r=8,p=1).hex()

def create_user(p,email=None,password=None):
    p=profile_data(p); uid=secrets.token_urlsafe(18); token=secrets.token_urlsafe(32)
    if email is not None:
        email=email.strip().lower()
        if "@" not in email or not password or len(password)<8 or len(password)>128: raise RuleError("Valid email and 8–128 character password required")
    with db() as c:
        try: c.execute("INSERT INTO users(id,email,password,token_hash,profile) VALUES(?,?,?,?,?)",(uid,email,password_hash(password) if email else None,hash_token(token),json.dumps(p)))
        except sqlite3.IntegrityError: raise RuleError("Email already registered")
    return token

def login(email,password):
    if len(password)>128: raise RuleError("Invalid credentials")
    with db() as c:
        u=c.execute("SELECT * FROM users WHERE email=?",(email.strip().lower(),)).fetchone()
        if not u or not u["password"] or not hmac.compare_digest(u["password"],password_hash(password,u["password"].split(":")[0])): raise RuleError("Invalid credentials")
        token=secrets.token_urlsafe(32)
        c.execute("UPDATE users SET token_hash=? WHERE id=?",(hash_token(token),u["id"]))
        return token

def auth(token):
    with db() as c:
        row=c.execute("SELECT id FROM users WHERE token_hash=?",(hash_token(token),)).fetchone()
        return row["id"] if row else None

def user(c,uid):
    u=c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
    if not u: raise RuleError("Unknown user")
    return u

def profile(uid):
    with db() as c: return json.loads(user(c,uid)["profile"])

def update_profile(uid,p):
    p=profile_data(p)
    with db() as c:
        user(c,uid)
        c.execute("UPDATE users SET profile=?,cart='{}',revision=revision+1 WHERE id=?",(json.dumps(p),uid))
        c.execute("DELETE FROM chat WHERE user_id=?",(uid,))
    return p

def distance(r,p):
    lat,lng=(p["lat"],p["lng"]) if p["lat"] is not None else CENTRES[p["city"]]
    a,b=map(math.radians,(lat,r["lat"]))
    h=math.sin((b-a)/2)**2+math.cos(a)*math.cos(b)*math.sin(math.radians(r["lng"]-lng)/2)**2
    return 6371*2*math.asin(min(1,math.sqrt(h)))

def eta(d,r,p): return d["prep_minutes"]+math.ceil(distance(r,p)*60/25)+4

def eligible(d,p):
    return d["veg_type"] in DIETS[p["diet"]] and (p["diet"]!="jain" or d["jain_friendly"]) and not set(map(norm,d["allergens"])) & set(p["allergens"])

def public_dish(d,p):
    r=RESTAURANTS[d["restaurant_id"]]
    return {**d,"dish_id":d["id"],"restaurant_name":r["name"],"city":r["city"],"cuisine":r["cuisine"],"eta_minutes":eta(d,r,p),"distance_km":round(distance(r,p),2)}

def search(uid,query="",cuisine=None,city=None,diet=None,veg=None,max_price=None,min_rating=None,max_eta=None,spice_level=None,max_spice=None,allergens=None,restaurant_id=None,limit=25,quantity=1):
    p=profile(uid); results=[]
    if city and city.lower()!=p["city"].lower(): return {"restaurants":[],"dishes":[],"count":0}
    if diet=="egg": diet="eggetarian"
    if diet=="non-veg": diet="nonveg"
    extra=set(map(norm,allergens or []))
    for d in DISHES.values():
        r=RESTAURANTS[d["restaurant_id"]]
        if r["city"]!=p["city"] or not r["is_open"] or not eligible(d,p): continue
        if extra & set(map(norm,d["allergens"])): continue
        if diet and (diet not in DIETS or d["veg_type"] not in DIETS[diet] or (diet=="jain" and not d["jain_friendly"])): continue
        if veg is True and d["veg_type"]!="veg": continue
        if restaurant_id and r["id"]!=restaurant_id: continue
        if query and not any(query.lower() in value.lower() for value in (d["name"],r["name"],r["cuisine"])): continue
        if cuisine and cuisine.lower() not in r["cuisine"].lower(): continue
        if d["price"]*quantity>min(p["budget"], max_price if max_price is not None else p["budget"]): continue
        if min_rating is not None and r["rating"]<min_rating: continue
        if max_eta is not None and eta(d,r,p)>max_eta: continue
        if spice_level is not None and d["spice_level"]<spice_level: continue
        if max_spice is not None and d["spice_level"]>max_spice: continue
        results.append(public_dish(d,p))
    results.sort(key=lambda x:(-x["rating"],x["eta_minutes"],x["price"],x["id"]))
    results=results[:max(1,min(limit,100))]
    restaurants=[]
    for rid in dict.fromkeys(d["restaurant_id"] for d in results):
        r=RESTAURANTS[rid]; matches=[d for d in results if d["restaurant_id"]==rid]
        restaurants.append({**{k:v for k,v in r.items() if k!="description"},"restaurant_id":rid,"eta_minutes":min(d["eta_minutes"] for d in matches),"dishes":matches})
    return {"restaurants":restaurants,"dishes":results,"count":len(results)}

def menu(uid,restaurant_id):
    p=profile(uid); r=RESTAURANTS.get(restaurant_id)
    if not r or r["city"]!=p["city"]: raise RuleError("Restaurant unavailable in your city")
    dishes=[{**public_dish(d,p),"eligible":eligible(d,p) and r["is_open"]} for d in DISHES.values() if d["restaurant_id"]==restaurant_id]
    return {"restaurant":{k:v for k,v in r.items() if k!="description"},"dishes":dishes}

def cart_details(cart,p):
    rows=[{**public_dish(DISHES[did],p),"quantity":q,"subtotal":DISHES[did]["price"]*q} for did,q in cart.items()]
    return {"items":rows,"total":sum(d["subtotal"] for d in rows),"currency":"INR","eta_minutes":max((d["eta_minutes"] for d in rows),default=0)}

def validate_cart(cart,p):
    for did,q in cart.items():
        d=DISHES.get(did)
        if not d or type(q)!=int or not 1<=q<=100: raise RuleError("Invalid dish or quantity")
        r=RESTAURANTS[d["restaurant_id"]]
        if r["city"]!=p["city"] or not r["is_open"]: raise RuleError("Restaurant closed or outside your city")
        if not eligible(d,p): raise RuleError("Dish violates your diet or allergen profile")
    result=cart_details(cart,p)
    if result["total"]>p["budget"]: raise RuleError("Cart exceeds your budget; change your budget explicitly in profile")
    return result

def view(uid):
    with db() as c:
        u=user(c,uid); return cart_details(json.loads(u["cart"]),json.loads(u["profile"]))

def edit(uid,dish_id,quantity=1,action="add",max_total=None,replace_dish_id=None):
    with db() as c:
        u=user(c,uid); p=json.loads(u["profile"]); cart=json.loads(u["cart"])
        if action=="clear": cart={}
        elif action=="remove": cart.pop(dish_id,None)
        elif action=="replace":
            if replace_dish_id not in cart: raise RuleError("Original dish is not in your cart")
            cart.pop(replace_dish_id); cart[dish_id]=quantity
        elif action=="set": 
            if quantity==0: cart.pop(dish_id,None)
            else: cart[dish_id]=quantity
        elif action=="add":
            if quantity<1: raise RuleError("Quantity must be positive")
            cart[dish_id]=cart.get(dish_id,0)+quantity
        else: raise RuleError("Invalid action")
        details=validate_cart(cart,p)
        if max_total is not None and details["total"]>max_total: raise RuleError("Cart exceeds requested budget")
        c.execute("UPDATE users SET cart=?,revision=revision+1 WHERE id=?",(json.dumps(cart),uid))
        return details

def preview(uid):
    with db() as c:
        u=user(c,uid); cart=json.loads(u["cart"]); p=json.loads(u["profile"])
        if not cart: raise RuleError("Cart is empty")
        details=validate_cart(cart,p); cid=secrets.token_urlsafe(24); expires=time.time()+300
        high=details["total"]>2000
        c.execute("DELETE FROM confirmations WHERE user_id=?",(uid,))
        c.execute("INSERT INTO confirmations VALUES(?,?,?,?,?)",(cid,uid,u["revision"],expires,int(high)))
        return {**details,"confirmation_id":cid,"expires_at":expires,"requires_additional_confirmation":high}

def place(uid,confirmation_id,confirm_high_value=False):
    with db() as c:
        u=user(c,uid); conf=c.execute("SELECT * FROM confirmations WHERE id=? AND user_id=?",(confirmation_id,uid)).fetchone()
        if not conf or conf["expires"]<=time.time() or conf["revision"]!=u["revision"]: raise RuleError("Missing, expired or stale confirmation. Preview again.")
        if conf["high"] and not confirm_high_value: raise RuleError("Additional explicit confirmation required for orders above ₹2,000")
        p=json.loads(u["profile"]); cart=json.loads(u["cart"])
        if not cart: raise RuleError("Cart empty")
        details=validate_cart(cart,p); oid="TG-"+secrets.token_hex(8); now=time.time()
        details.update({"address":p["address"],"city":p["city"]})
        c.execute("INSERT INTO orders(id,user_id,created,details) VALUES(?,?,?,?)",(oid,uid,now,json.dumps(details)))
        c.execute("DELETE FROM confirmations WHERE user_id=?",(uid,))
        c.execute("UPDATE users SET cart='{}',revision=revision+1 WHERE id=?",(uid,))
        return {"order_id":oid,"status":"PLACED",**details}

def order_result(row):
    elapsed=time.time()-row["created"]
    interval=max(1,int(os.getenv("SIM_STEP_SECONDS","15")))
    status="CANCELLED" if row["cancelled"] else STATUS[min(4,max(0,int(elapsed/interval)))]
    return {"order_id":row["id"],"status":status,"created_at":row["created"],**json.loads(row["details"])}

def track(uid,order_id):
    with db() as c:
        row=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(order_id,uid)).fetchone()
        if not row: raise RuleError("Order not found")
        return order_result(row)

def cancel(uid,order_id):
    with db() as c:
        row=c.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(order_id,uid)).fetchone()
        if not row: raise RuleError("Order not found")
        if order_result(row)["status"] not in ("PLACED","ACCEPTED"): raise RuleError("Order can no longer be cancelled")
        c.execute("UPDATE orders SET cancelled=1 WHERE id=? AND user_id=?",(order_id,uid))
        return {"order_id":order_id,"status":"CANCELLED"}

def history(uid):
    with db() as c: return [order_result(r) for r in c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY created DESC LIMIT 20",(uid,))]

def chat_state(uid):
    with db() as c:
        r=c.execute("SELECT state FROM chat WHERE user_id=?",(uid,)).fetchone()
        return json.loads(r["state"]) if r else {}

def save_state(uid,state):
    with db() as c: c.execute("INSERT INTO chat VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET state=excluded.state",(uid,json.dumps(state)))
