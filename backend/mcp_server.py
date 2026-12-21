from contextvars import ContextVar
from typing import Annotated, Literal
from pydantic import Field
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from . import commerce as c
from .schemas import SearchResult,MenuResult,Cart,Preview,Order,Cancellation

identity: ContextVar[str] = ContextVar("identity")
mcp=FastMCP("Twiggy Genie",stateless_http=True,json_response=True,streamable_http_path="/mcp", transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

@mcp.tool()
def search_restaurants(query:str="",cuisine:str|None=None,city:str|None=None,diet:str|None=None,veg:bool|None=None,max_price:float|None=None,min_rating:float|None=None,max_eta:int|None=None,spice_level:int|None=None,max_spice:int|None=None,allergens:list[str]|None=None,restaurant_id:str|None=None,limit:Annotated[int,Field(ge=1,le=100)]=25,quantity:Annotated[int,Field(ge=1,le=100)]=1,max_eta_minutes:int|None=None,exclude_allergens:list[str]|None=None,veg_type:str|None=None,max_budget:float|None=None)->SearchResult:
    """Search eligible dishes and restaurants. Price cap applies to requested quantity. Spice level is minimum. Results never include restaurant descriptions."""
    return SearchResult.model_validate(c.search(identity.get(),query,cuisine,city,diet or veg_type,veg,max_price if max_price is not None else max_budget,min_rating,max_eta if max_eta is not None else max_eta_minutes,spice_level,max_spice,(allergens or [])+(exclude_allergens or []),restaurant_id,limit,quantity))

@mcp.tool()
def get_menu(restaurant_id:str)->MenuResult:
    """Show restaurant menu and eligibility flags. Ineligible dishes cannot be added."""
    return MenuResult.model_validate(c.menu(identity.get(),restaurant_id))

@mcp.tool()
def add_to_cart(dish_id:str,quantity:Annotated[int,Field(ge=0,le=100)]=1,action:Literal["add","set","remove","clear","replace"]="add",max_total:float|None=None,replace_dish_id:str|None=None)->Cart:
    """Edit cart. Set replaces quantity, remove deletes item, replace swaps atomically. No unsafe dish or over-budget cart is allowed."""
    return Cart.model_validate(c.edit(identity.get(),dish_id,quantity,action,max_total,replace_dish_id))

@mcp.tool()
def view_cart()->Cart:
    """Return authenticated user's current cart."""
    return Cart.model_validate(c.view(identity.get()))

@mcp.tool()
def preview_order()->Preview:
    """Preview current cart and issue five-minute single-use confirmation ID. Show preview to user and wait for explicit yes."""
    return Preview.model_validate(c.preview(identity.get()))

@mcp.tool()
def place_order(confirmation_id:str,confirm_high_value:bool=False)->Order:
    """Place only after explicit user approval of preview. Above ₹2,000 requires a second explicit approval and confirm_high_value=true."""
    return Order.model_validate(c.place(identity.get(),confirmation_id,confirm_high_value))

@mcp.tool()
def track_order(order_id:str)->Order:
    """Track an order owned by authenticated user."""
    return Order.model_validate(c.track(identity.get(),order_id))

@mcp.tool()
def cancel_order(order_id:str)->Cancellation:
    """Cancel your order only before preparation begins."""
    return Cancellation.model_validate(c.cancel(identity.get(),order_id))
