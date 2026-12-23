"""Genie uses the remote MCP transport, including in offline evaluation mode."""
import os,re,json,time,logging
import httpx
from dotenv import load_dotenv
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from . import commerce as c

YES={"yes","confirm","yes please","place order","confirm order","haan","ha","yes, confirm","yes confirm"}
NO={"no","cancel","not now","no thanks"}
DESSERTS=["gulab jamun","rasmalai","fruit custard","chocolate brownie","peanut chikki"]
LOG=logging.getLogger(__name__)
load_dotenv()

def parse(text):
    t=text.lower().strip()
    f={}
    budget=re.search(r"(?:under|below|within|budget(?: of)?|less than|up to)\s*(?:₹|rs\.?\s*)?\s*(\d+)",t)
    if budget: f["max_price"]=int(budget[1])
    mins=re.search(r"(\d+)\s*(?:minutes?|mins?)",t)
    if mins: f["max_eta"]=int(mins[1])
    if budget and mins and budget[1]==mins[1] and "budget" not in t and "under" not in t and "below" not in t: f.pop("max_price",None)
    if "less spicy" in t or "mild" in t or "not spicy" in t: f["max_spice"]=2
    elif "spicy" in t or "teekha" in t: f["spice_level"]=4
    if "jain" in t: f["diet"]="jain"
    elif re.search(r"\b(?:vegetarian|veg)\b",t) and "nonveg" not in t: f["diet"]="veg"
    for cuisine in ["south indian","north indian","chinese","street food","seafood","healthy"]:
        if cuisine in t: f["cuisine"]=cuisine
    allergies=[]
    for alias in ["peanuts","peanut","dairy","milk","gluten","soy","egg","tree nuts","shellfish"]:
        if re.search(r"(?:no |without |allergic to |avoid )"+re.escape(alias)+r"\b",t) or alias+" free" in t: allergies.append(c.norm(alias))
    if allergies: f["allergens"]=list(set(allergies))
    q=re.search(r"\b(\d+)\s+(?:paneer|chicken|veg|biryani|dosa|items|orders)",t)
    qty=int(q[1]) if q else (2 if re.search(r"\b(?:for two|for 2|make it two|do log)\b",t) else 1)
    if re.search(r"\b(?:dessert|sweet)\b",t): f["cuisine"]="Desserts"
    names=sorted({d["name"].split(" (")[0].lower() for d in c.DISHES.values()},key=len,reverse=True)
    for name in names+["chicken biryani","paneer biryani","biryani","paneer","dosa"]:
        if name in t: f["query"]=name; break
    for r in c.RESTAURANTS.values():
        if r["name"].lower() in t: f["query"]=r["name"]; break
    # A named restaurant that does not exist must not be invented.
    named=re.search(r"\bfrom (.+?)(?:,|$)",t)
    if named and "query" not in f: f["query"]=named[1].strip()
    f["quantity"]=qty
    return f

def model_config():
    """Select a provider without ever sending its secret to the browser."""
    provider=os.getenv("AI_PROVIDER","groq").strip().lower()
    if provider=="groq":
        return provider,os.getenv("GROQ_API_KEY"),os.getenv("GROQ_MODEL","openai/gpt-oss-20b"),"https://api.groq.com/openai/v1/chat/completions"
    if provider=="openai":
        return provider,os.getenv("OPENAI_API_KEY"),os.getenv("OPENAI_MODEL","gpt-5.4-mini"),"https://api.openai.com/v1/chat/completions"
    return "offline",None,None,None

async def llm_search(text,profile,tools,transport=None):
    """Ask the configured model for a typed search call; never give it order tools."""
    provider,key,model,url=model_config()
    if not key: return {},0
    tool=next(t for t in tools if t.name=="search_restaurants")
    # Minimize user data: exact address and coordinates are unnecessary.
    safe_profile={k:profile[k] for k in ("diet","allergens","city","budget") if k in profile}
    async with httpx.AsyncClient(timeout=20,transport=transport) as client:
        payload={
            "model":model,
            "messages":[{"role":"system","content":"Extract safe food search filters using the tool. Do not change the profile. Ask for clarification if unclear. Never order or add items. Profile: "+json.dumps(safe_profile)},{"role":"user","content":text}],
            "tools":[{"type":"function","function":{"name":tool.name,"description":tool.description,"parameters":tool.inputSchema}}],
            "max_completion_tokens":1000,
        }
        r=await client.post(url,headers={"Authorization":"Bearer "+key},json=payload)
        r.raise_for_status(); data=r.json()
    calls=data["choices"][0]["message"].get("tool_calls") or []
    args=json.loads(calls[0]["function"]["arguments"]) if calls and calls[0]["function"]["name"]==tool.name else {}
    if not isinstance(args,dict): args={}
    # An untrusted model must not control user identity, order approval or arbitrary tools.
    permitted={"query","cuisine","diet","veg","max_price","min_rating","max_eta","spice_level","max_spice","allergens","restaurant_id","quantity"}
    clean={k:v for k,v in args.items() if k in permitted and v is not None}
    for k in ("quantity","max_eta","spice_level","max_spice"):
        if k in clean and (type(clean[k]) is not int or clean[k]<1): clean.pop(k)
    if clean.get("quantity",1)>100: clean.pop("quantity")
    if "allergens" in clean and (not isinstance(clean["allergens"],list) or not all(isinstance(x,str) for x in clean["allergens"])):
        clean.pop("allergens")
    usage=data.get("usage") or {}
    return clean,int(usage.get("total_tokens") or 0)

async def run(uid,token,text,emit=None,base_url=None):
    trace=[]; start=time.perf_counter(); tokens=0; state=c.chat_state(uid); p=c.profile(uid)
    provider,key,model,_=model_config(); model_status="not_used" if key else "not_configured"
    async def finish(reply,kind="message",**extra):
        c.save_state(uid,state)
        return {"reply":reply,"kind":kind,"trace":trace,"cart":c.view(uid),"latency_ms":round((time.perf_counter()-start)*1000,2),"llm_tokens":tokens,"llm_provider":provider,"llm_model":model,"llm_status":model_status,**extra}
    async with httpx.AsyncClient(headers={"Authorization":"Bearer "+token},timeout=35,trust_env=False) as http:
      async with streamable_http_client((base_url or os.getenv("MCP_URL","http://127.0.0.1:8000/mcp")),http_client=http) as (read,write,_):
       async with ClientSession(read,write) as session:
        await session.initialize()
        async def call(name,**args):
            if emit: await emit({"type":"tool","name":name,"status":"running"})
            res=await session.call_tool(name,args)
            trace.append(name)
            if emit: await emit({"type":"tool","name":name,"status":"error" if res.isError else "done"})
            if res.isError: raise c.RuleError(res.content[0].text if res.content else "Tool rejected the request")
            return res.structuredContent or json.loads(res.content[0].text)
        async def make_preview():
            prev=await call("preview_order")
            state["pending"]=prev["confirmation_id"]; state["high"]=prev["requires_additional_confirmation"]; state["approved_once"]=False
            return await finish("Your cart is ready: ₹"+str(prev["total"])+", about "+str(prev["eta_minutes"])+" minutes. Please review the cart and say yes to order.","preview",preview=prev)
        try:
            t=text.lower().strip().rstrip("!.")
            if t in YES:
                if not state.get("pending"): return await finish("There is no recent preview. What would you like to order?","clarify")
                if state.get("high") and not state.get("approved_once"):
                    state["approved_once"]=True
                    return await finish("This order exceeds ₹2,000. Please confirm again by saying yes.","high_confirmation")
                result=await call("place_order",confirmation_id=state["pending"],confirm_high_value=bool(state.get("approved_once")))
                state.clear()
                return await finish("Order placed! Your order ID is "+result["order_id"]+".","ordered",order=result)
            if t in NO:
                state.pop("pending",None)
                return await finish("No order placed. Your cart is still available.")
            state.pop("pending",None)
            if re.search(r"\b(track|tracking|status|cancel)\b",t):
                orders=c.history(uid); match=re.search(r"tg-[a-f0-9]+",t)
                oid=match[0].upper()[:3]+match[0][3:] if match else (orders[0]["order_id"] if orders else None)
                if not oid: return await finish("You have no order to track.","clarify")
                result=await call("cancel_order" if "cancel" in t else "track_order",order_id=oid)
                return await finish("Order "+oid+": "+result["status"],"tracking",order=result)
            cart=await call("view_cart")
            if t in {"clear cart","empty cart"}:
                await call("add_to_cart",dish_id="",action="clear")
                state.clear()
                return await finish("Cart cleared.")
            if "usual" in t or "same as last" in t:
                past=next((o for o in c.history(uid) if o["status"]!="CANCELLED"),None)
                if not past: return await finish("You have no past orders yet. What would you like?","clarify")
                if cart["items"]: return await finish("Clear the existing cart before repeating your last order.","clarify")
                # Replay one item at a time; rollback partial cart on error.
                try:
                    for item in past["items"]:
                        await call("add_to_cart",dish_id=item["id"],quantity=item["quantity"])
                except c.RuleError:
                    await call("add_to_cart",dish_id="",action="clear")
                    return await finish("Your previous meal no longer fits your current preferences or budget.","alternative")
                return await make_preview()
            if t in {"checkout","preview","show cart","order my cart"}:
                if not cart["items"]: return await finish("What would you like to add?","clarify")
                return await make_preview()
            if re.search(r"\bmake it (?:two|three|one|\d+)\b",t):
                if len(cart["items"])!=1: return await finish("Which dish should I change the quantity of?","clarify")
                raw=t.split("make it ")[1].split()[0]; qty={"one":1,"two":2,"three":3}.get(raw,int(raw) if raw.isdigit() else 1)
                await call("add_to_cart",dish_id=cart["items"][0]["id"],quantity=qty,action="set",max_total=state.get("request_budget"))
                return await make_preview()
            if t in {"something nice","food","order food","hi","hello","kuch achha","something"}:
                return await finish("What kind of food would you like — a meal, snack or dessert?","clarify")
            filters=parse(t)
            if filters.get("quantity",1)>=10 and p["budget"]<=2000:
                # Ask for explicit budget before attempting a large bulk order.
                return await finish("That large order may exceed ₹2,000 and your saved budget. Please review and update your budget in Preferences, then repeat your request.","high_confirmation")
            if not any(k!="quantity" for k in filters):
                if key:
                    try:
                        tools=(await session.list_tools()).tools
                        model_filters,tokens=await llm_search(text,p,tools)
                        model_status="ok"
                        filters.update(model_filters)
                    except httpx.HTTPStatusError as exc:
                        model_status="provider_http_"+str(exc.response.status_code)
                        LOG.warning("LLM provider returned HTTP %d; using safe deterministic fallback",exc.response.status_code)
                    except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError) as exc:
                        model_status="provider_unavailable"
                        LOG.warning("LLM interpretation unavailable (%s); using safe deterministic fallback",type(exc).__name__)
                if not any(k!="quantity" for k in filters) and not re.search(r"\b(lunch|dinner|breakfast|snack|meal)\b",t):
                    return await finish("What dish or cuisine would you prefer?","clarify")
            # Dessert cuisine in dataset is imperfect; require dessert name below.
            search_filters=dict(filters); search_filters["limit"]=100
            if "swap" in t:
                if len(cart["items"])!=1: return await finish("Which cart item should I replace?","clarify")
                old=cart["items"][0]
                search_filters.pop("query",None); search_filters.setdefault("max_spice",max(1,old["spice_level"]-1))
                search_filters["quantity"]=old["quantity"]
                previous=state.get("request_filters",{})
                for key in ("diet","allergens","max_eta"):
                    if key in previous: search_filters.setdefault(key,previous[key])
            else:
                state["request_filters"]={k:v for k,v in filters.items() if k in ("diet","allergens","max_eta")}
            if "max_price" in filters: state["request_budget"]=filters["max_price"]
            requested_cap=state.get("request_budget")
            if requested_cap is not None: search_filters["max_price"]=min(search_filters.get("max_price",requested_cap),requested_cap)
            if cart["items"] and "swap" not in t and not t.startswith("add "):
                return await finish("You already have items in your cart. Should I clear the cart or change an existing item?","clarify")
            if cart["items"] and t.startswith("add "):
                for k,v in state.get("request_filters",{}).items(): search_filters.setdefault(k,v)
            result=await call("search_restaurants",**search_filters)
            dishes=result.get("dishes",[])
            if "swap" in t: dishes=[d for d in dishes if d["id"]!=cart["items"][0]["id"]]
            if filters.get("cuisine")=="Desserts": dishes=[d for d in dishes if any(n in d["name"].lower() for n in DESSERTS)]
            if not dishes:
                return await finish("I couldn't find an exact match within your diet, allergens, budget and delivery preferences. Would you like a different dish or cuisine?","alternative")
            d=dishes[0]; qty=filters.get("quantity",1)
            edit={"dish_id":d["id"],"quantity":qty,"max_total":requested_cap}
            if "swap" in t: edit.update(action="replace",replace_dish_id=cart["items"][0]["id"],quantity=cart["items"][0]["quantity"])
            await call("add_to_cart",**edit)
            return await make_preview()
        except c.RuleError as exc:
            state.pop("pending",None)
            message = str(exc)
            if "no longer be cancelled" in message.lower():
                message = "Your order has already been delivered or is too far along to  cancel."
            return await finish(message,"rejected")
