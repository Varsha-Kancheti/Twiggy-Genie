import json,os,asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import commerce as c
from .mcp_server import mcp,identity
from .agent import run

mcp_app=mcp.streamable_http_app()
@asynccontextmanager
async def lifespan(app):
    c.init()
    async with mcp.session_manager.run(): yield

app=FastAPI(title="Twiggy Commerce",lifespan=lifespan)
@app.middleware("http")
async def authenticate(request,call_next):
    if request.url.path.startswith("/mcp"):
        origin=request.headers.get("origin")
        allowed=os.getenv("ALLOWED_MCP_ORIGINS","").split(",")
        if origin and origin not in allowed and not origin.startswith(("http://localhost:","http://127.0.0.1:")):
            return JSONResponse({"error":"Origin not allowed"},403)
        token=request.headers.get("authorization","")
        uid=c.auth(token[7:]) if token.lower().startswith("bearer ") else None
        if not uid: return JSONResponse({"error":"Invalid bearer token"},401,headers={"WWW-Authenticate":"Bearer"})
        marker=identity.set(uid)
        try: return await call_next(request)
        finally: identity.reset(marker)
    return await call_next(request)

@app.exception_handler(c.RuleError)
async def invalid(request,e): return JSONResponse({"detail":str(e)},400)

def credentials(request:Request):
    token=request.headers.get("authorization","")
    if not token.lower().startswith("bearer "): raise HTTPException(401,"Bearer token required")
    uid=c.auth(token[7:])
    if not uid: raise HTTPException(401,"Invalid token")
    return uid,token[7:]

class Signup(BaseModel):
    email:str
    password:str
    profile:c.Profile=Field(default_factory=c.Profile)

class Login(BaseModel):
    email:str
    password:str

class Chat(BaseModel):
    message:str=Field(min_length=1,max_length=2000)

@app.post("/api/eval/token")
def eval_token(profile:c.Profile):
    return {"token":c.create_user(profile)}

@app.post("/api/signup")
def signup(body:Signup): return {"token":c.create_user(body.profile,body.email,body.password)}
@app.post("/api/login")
def login(body:Login): return {"token":c.login(body.email,body.password)}
@app.get("/api/profile")
def profile(auth=Depends(credentials)): return c.profile(auth[0])
@app.put("/api/profile")
def update(body:c.Profile,auth=Depends(credentials)): return c.update_profile(auth[0],body)
@app.get("/api/cart")
def cart(auth=Depends(credentials)): return c.view(auth[0])
@app.get("/api/orders")
def orders(auth=Depends(credentials)): return c.history(auth[0])
@app.get("/api/orders/{order_id}")
def order(order_id:str,auth=Depends(credentials)): return c.track(auth[0],order_id)
@app.get("/api/restaurants")
def search(query:str="",cuisine:str|None=None,max_price:float|None=None,max_eta:int|None=None,min_rating:float|None=None,auth=Depends(credentials)):
    return c.search(auth[0],query=query,cuisine=cuisine,max_price=max_price,max_eta=max_eta,min_rating=min_rating)
@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id:str,auth=Depends(credentials)): return c.menu(auth[0],restaurant_id)
@app.get("/api/health")
def health(): return {"ok":True,"restaurants":len(c.RESTAURANTS),"dishes":len(c.DISHES)}
@app.post("/api/chat")
async def chat(body:Chat,auth=Depends(credentials)):
    return await run(*auth,body.message)
@app.post("/api/chat/stream")
async def chat_stream(body:Chat,auth=Depends(credentials)):
    queue=asyncio.Queue()
    async def emit(event): await queue.put(event)
    async def work():
        try: await queue.put({"type":"result",**await run(*auth,body.message,emit)})
        except Exception: await queue.put({"type":"error","reply":"Genie could not reach its tools. Please try again."})
        finally: await queue.put(None)
    async def events():
        task=asyncio.create_task(work())
        try:
            while (event:=await queue.get()) is not None:
                yield "data: "+json.dumps(event,ensure_ascii=False)+"\n\n"
        finally: task.cancel()
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

class CartEdit(BaseModel):
    dish_id:str
    quantity:int=Field(default=1,ge=0,le=100)
    action:str="add"
    max_total:float|None=None
    replace_dish_id:str|None=None

class Confirmation(BaseModel):
    confirmation_id:str
    confirm_high_value:bool=False

@app.post("/api/cart")
def edit_cart(body:CartEdit,auth=Depends(credentials)):
    return c.edit(auth[0],**body.model_dump())
@app.post("/api/orders/preview")
def preview(auth=Depends(credentials)): return c.preview(auth[0])
@app.post("/api/orders")
def place(body:Confirmation,auth=Depends(credentials)):
    return c.place(auth[0],**body.model_dump())
@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id:str,auth=Depends(credentials)): return c.cancel(auth[0],order_id)


# Mount MCP at root after API routes; add frontend routes before it.
dist=Path(__file__).resolve().parents[1]/"frontend/dist"
if dist.exists():
    app.mount("/assets",StaticFiles(directory=dist/"assets"),name="assets")
    @app.get("/")
    def home(): return FileResponse(dist/"index.html")
else:
    @app.get("/")
    def home(): return {"message":"Twiggy API running. Build frontend or run Vite."}
app.mount("/",mcp_app)
