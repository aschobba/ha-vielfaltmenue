"""Constants for the VielfaltMenü integration."""

from datetime import timedelta

DOMAIN = "vielfaltmenue"

LOGIN_URL = "https://bestellung.vielfaltmenue.com/frontend/login"
IBS_BASE_URL = "https://ibs.vielfaltmenue.com"
DEFAULT_FRAME = "ibs4_2019_delegate"

CONF_CUSTOMER_NUMBER = "customer_number"
CONF_WEEKS_AHEAD = "weeks_ahead"
CONF_ORDER_DEADLINE = "order_deadline"
CONF_MEAL_DONE = "meal_done_time"

DEFAULT_WEEKS_AHEAD = 2
MAX_WEEKS_AHEAD = 6

# New orders: until this time on the previous working day (Mon-Fri).
DEFAULT_ORDER_DEADLINE = "11:00"

# After this time "Next meal" moves on to the following meal day.
DEFAULT_MEAL_DONE = "12:30"

# Current and upcoming weeks (cart, orders) every 15 minutes;
# past weeks and the order history once an hour.
UPDATE_INTERVAL = timedelta(minutes=15)
FULL_REFRESH_INTERVAL = timedelta(minutes=55)
