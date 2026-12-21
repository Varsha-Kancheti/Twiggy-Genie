"""Structured MCP outputs; fields are validated by the official SDK."""
from typing import Literal
from pydantic import BaseModel, ConfigDict
class Dish(BaseModel):
    model_config=ConfigDict(extra="allow")
    id:str
    dish_id:str
    restaurant_id:str
    restaurant_name:str
    name:str
    veg_type:Literal["veg","egg","nonveg"]
    jain_friendly:bool
    spice_level:int
    allergens:list[str]
    price:int
    prep_minutes:int
    rating:float
    eta_minutes:int
    distance_km:float
    city:str
    cuisine:str
class CartItem(Dish):
    quantity:int
    subtotal:int
class Restaurant(BaseModel):
    model_config=ConfigDict(extra="allow")
    id:str
    name:str
    city:str
    cuisine:str
    rating:float
    is_open:bool
class SearchResult(BaseModel):
    restaurants:list[Restaurant]
    dishes:list[Dish]
    count:int
class MenuResult(BaseModel):
    restaurant:Restaurant
    dishes:list[Dish]
class Cart(BaseModel):
    items:list[CartItem]
    total:int
    currency:str
    eta_minutes:int
class Preview(Cart):
    confirmation_id:str
    expires_at:float
    requires_additional_confirmation:bool
class Order(Cart):
    order_id:str
    status:str
    city:str
    address:str
    created_at:float|None=None
class Cancellation(BaseModel):
    order_id:str
    status:str
