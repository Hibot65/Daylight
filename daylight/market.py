"""Regular US equity sessions, in Eastern time (not extended-hours trading)."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")

def nth_weekday(y, m, weekday, n):
    d = date(y, m, 1)
    return d + timedelta(days=(weekday-d.weekday())%7+7*(n-1))

def observed(d):
    return d + timedelta(days={5:-1,6:1}.get(d.weekday(),0))

def easter(y):
    a=y%19; b,c=divmod(y,100); d,e=divmod(b,4)
    f=(b+8)//25; g=(b-f+1)//3
    h=(19*a+b-d-g+15)%30; i,k=divmod(c,4)
    l=(32+2*e+2*i-h-k)%7; m=(a+11*h+22*l)//451
    month,day=divmod(h+l-7*m+114,31)
    return date(y,month,day+1)

def holidays(y):
    new_year=date(y,1,1)
    return {new_year if new_year.weekday()==5 else observed(new_year),
            nth_weekday(y,1,0,3),nth_weekday(y,2,0,3),easter(y)-timedelta(days=2),
            nth_weekday(y,5,0,5) if nth_weekday(y,5,0,5).month==5 else nth_weekday(y,5,0,4),
            observed(date(y,6,19)),observed(date(y,7,4)),nth_weekday(y,9,0,1),
            nth_weekday(y,11,3,4),observed(date(y,12,25))}

def market_state(now):
    local=datetime.fromtimestamp(now,EASTERN)
    day=local.date()
    if day.weekday()>=5 or day in holidays(day.year): return "closed"
    early=day in {nth_weekday(day.year,11,3,4)+timedelta(days=1),date(day.year,12,24),date(day.year,7,3)}
    minute=local.hour*60+local.minute
    return "open" if 570<=minute<(780 if early else 960) else "closed"
