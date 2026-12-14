"""Use Brazilian clinic time in the cloud instead of the server's UTC clock."""
import datetime as dt
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

def now():
    try: tz=ZoneInfo('America/Sao_Paulo')
    except ZoneInfoNotFoundError: tz=dt.timezone(dt.timedelta(hours=-3))
    return dt.datetime.now(tz).replace(tzinfo=None)

def today(): return now().date()
