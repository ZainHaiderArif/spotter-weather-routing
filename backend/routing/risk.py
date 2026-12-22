RANK = {'Low': 0, 'Moderate': 1, 'High': 2, 'Severe': 3, 'No Travel': 4}

def band(value, limits):
    for upper, label in limits:
        if value < upper:
            return label
    return 'No Travel'

def classify_weather(*, wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> str:
    wind = band(wind_mph, [(25, 'Low'), (35, 'Moderate'), (45, 'High'), (55, 'Severe')])
    rain = ('Low' if rain_in_hr < .10 else 'Moderate' if rain_in_hr < .25 else 'High' if rain_in_hr < .50 else 'Severe' if rain_in_hr <= 1 else 'No Travel')
    snow = ('Low' if snow_in_hr < .5 else 'Moderate' if snow_in_hr < 1 else 'High' if snow_in_hr < 2 else 'Severe' if snow_in_hr <= 3 else 'No Travel')
    if wind_mph >= 55:
        return 'No Travel'
    if 45 <= wind_mph < 55 and load_lb > 30000:
        return 'No Travel'
    if 35 <= wind_mph < 45 and load_lb > 40000:
        wind = 'Severe'
    return max((wind, rain, snow), key=RANK.__getitem__)

def route_sort_key(route: dict) -> tuple:
    """Assessment priority: severe exposure, high exposure, mean risk, then time."""
    miles = route['risk_miles']
    return (miles['severe'], miles['high'], miles['average'], route['duration_hours'])
