"""Provider-backed route planning using public OSM and Open-Meteo services."""
import json
import math
import urllib.error
import urllib.parse
import urllib.request
import time
from functools import lru_cache
from threading import Lock
from datetime import datetime, timedelta, timezone

from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import csrf_exempt
from .risk import classify_weather, route_sort_key

USER_AGENT = 'SpotterWeatherRoutingAssessment/1.0'
ORSRM = 'https://router.project-osrm.org/route/v1/driving/'
NOMINATIM = 'https://nominatim.openstreetmap.org/search'
OPEN_METEO = 'https://api.open-meteo.com/v1/forecast'
RANK = {'Low': 0, 'Moderate': 1, 'High': 2, 'Severe': 3, 'No Travel': 4}
_geocode_lock = Lock()
_last_geocode = 0.0

class ProviderError(Exception):
    pass

def get_json(url):
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT})
    last_error = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=40) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            last_error = error
            if error.code not in (429, 502, 503, 504) or attempt == 2:
                raise ProviderError(f'{error.code} from {urllib.parse.urlparse(url).netloc}; retry later') from error
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            last_error = error
            if attempt == 2:
                raise ProviderError(str(error)) from error
        time.sleep(1.5 * (attempt + 1))
    raise ProviderError(str(last_error))

@lru_cache(maxsize=256)
def geocode(place):
    global _last_geocode
    # Respect the public Nominatim service's one request/second application limit.
    with _geocode_lock:
        delay = 1.05 - (time.monotonic() - _last_geocode)
        if delay > 0:
            time.sleep(delay)
        _last_geocode = time.monotonic()
    query = urllib.parse.urlencode({'q': place, 'format': 'jsonv2', 'limit': 1})
    results = get_json(f'{NOMINATIM}?{query}')
    if not results:
        raise ProviderError(f'Could not find location “{place}”. Try a city, state, or postal code.')
    item = results[0]
    return {'label': ', '.join(item.get('display_name', place).split(',')[:3]), 'lat': float(item['lat']), 'lon': float(item['lon'])}

def haversine(a, b):
    lat1, lon1 = math.radians(a[1]), math.radians(a[0])
    lat2, lon2 = math.radians(b[1]), math.radians(b[0])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 3958.7613 * 2 * math.asin(math.sqrt(h))

def sample_geometry(coords, interval):
    lengths = [haversine(a, b) for a, b in zip(coords, coords[1:])]
    total = sum(lengths)
    if total <= 0:
        raise ProviderError('Routing provider returned a route with no distance.')
    targets = list(range(interval, int(total), interval)) + [total]
    result, segment, prefix = [], 0, 0.0
    for target in targets:
        while segment < len(lengths) - 1 and prefix + lengths[segment] < target:
            prefix += lengths[segment]
            segment += 1
        ratio = (target - prefix) / lengths[segment] if lengths[segment] else 0
        a, b = coords[segment], coords[segment + 1]
        result.append({'mile': round(target, 2), 'lon': a[0] + (b[0] - a[0]) * ratio, 'lat': a[1] + (b[1] - a[1]) * ratio})
    return result, total

def weather_for(points, departure, duration_s, forecast_hour, load):
    checkpoints = []
    start = departure + timedelta(hours=forecast_hour)
    for offset in range(0, len(points), 20):
        batch = points[offset:offset + 20]
        params = urllib.parse.urlencode({
            'latitude': ','.join(f"{p['lat']:.5f}" for p in batch),
            'longitude': ','.join(f"{p['lon']:.5f}" for p in batch),
            'hourly': 'wind_speed_10m,rain,snowfall', 'wind_speed_unit': 'mph',
            'precipitation_unit': 'inch', 'timezone': 'UTC', 'forecast_days': 16,
        })
        data = get_json(f'{OPEN_METEO}?{params}')
        locations = data if isinstance(data, list) else [data]
        for point, location in zip(batch, locations):
            arrival = start + timedelta(seconds=duration_s * point['mile'] / points[-1]['mile'])
            hourly = location.get('hourly', {})
            times = hourly.get('time', [])
            if not times:
                raise ProviderError('Weather provider returned no hourly forecast for a route checkpoint.')
            arrival_utc = arrival.astimezone(timezone.utc)
            idx = min(range(len(times)), key=lambda i: abs(datetime.fromisoformat(times[i]).replace(tzinfo=timezone.utc) - arrival_utc))
            wind = float(hourly['wind_speed_10m'][idx] or 0)
            rain = float(hourly['rain'][idx] or 0)
            snow = float(hourly['snowfall'][idx] or 0) / 2.54
            risk = classify_weather(wind_mph=wind, rain_in_hr=rain, snow_in_hr=snow, load_lb=load)
            checkpoints.append({**point, 'eta': arrival.isoformat(), 'wind_mph': round(wind, 1), 'rain_in_hr': round(rain, 3), 'snow_in_hr': round(snow, 3), 'risk': risk})
    return sorted(checkpoints, key=lambda c: c['mile'])

def build_route(route, index, interval, departure, forecast_hour, load):
    points, geometry_miles = sample_geometry(route['geometry']['coordinates'], interval)
    checkpoints = weather_for(points, departure, route['duration'], forecast_hour, load)
    severe = high = weighted_risk = previous = 0.0
    for point in checkpoints:
        segment = point['mile'] - previous
        if point['risk'] in ('Severe', 'No Travel'):
            severe += segment
        if point['risk'] == 'High':
            high += segment
        weighted_risk += RANK[point['risk']] * segment
        previous = point['mile']
    summary = {risk.lower().replace(' ', '_'): sum(c['risk'] == risk for c in checkpoints) for risk in RANK}
    return {'id': index + 1, 'name': f'Route option {index + 1}', 'road': route.get('legs', [{}])[0].get('summary') or f'Option {index + 1}', 'distance_miles': round(route['distance'] / 1609.344), 'duration_hours': round(route['duration'] / 3600, 2), 'geometry': route['geometry']['coordinates'], 'checkpoints': checkpoints, 'risk_miles': {'severe': round(severe, 1), 'high': round(high, 1), 'average': round(weighted_risk / geometry_miles, 3)}, 'summary': summary}

@require_GET
def health(_request):
    return JsonResponse({'status': 'ok', 'providers': ['Nominatim / OpenStreetMap', 'OSRM', 'Open-Meteo']})

@csrf_exempt
@require_POST
def plan_route(request):
    try:
        data = json.loads(request.body)
        origin, destination = str(data['origin']).strip(), str(data['destination']).strip()
        load, interval = float(data['load_lb']), int(data['interval_miles'])
        forecast_hour = int(data.get('forecast_hour', 0))
        departure = datetime.fromisoformat(str(data['departure']).replace('Z', '+00:00'))
        departure = departure.astimezone(timezone.utc) if departure.tzinfo else departure.astimezone(timezone.utc)
        if not origin or not destination or load < 0 or interval not in (10, 25, 50) or not 0 <= forecast_hour <= 48:
            return JsonResponse({'error': 'Enter both locations, nonnegative load, interval 10/25/50 miles, and forecast hour 0–48.'}, status=400)
        start, end = geocode(origin), geocode(destination)
        params = urllib.parse.urlencode({'alternatives': '3', 'steps': 'true', 'overview': 'full', 'geometries': 'geojson'})
        path = f"{start['lon']},{start['lat']};{end['lon']},{end['lat']}"
        data = get_json(f'{ORSRM}{path}?{params}')
        provider_routes = data.get('routes', [])
        if not provider_routes:
            raise ProviderError('Routing provider did not find a route for these locations.')
        # Public OSRM instances sometimes return fewer than the requested alternatives.
        # Ask the same routing engine for real waypoint-constrained corridors to fill the
        # set instead of fabricating geometries. Deduplicate routes by rounded distance.
        direct = provider_routes[0]
        dlon, dlat = end['lon'] - start['lon'], end['lat'] - start['lat']
        norm = math.hypot(dlon * math.cos(math.radians((start['lat'] + end['lat']) / 2)), dlat) or 1
        perp_lon = -dlat / norm / max(math.cos(math.radians((start['lat'] + end['lat']) / 2)), .2)
        perp_lat = dlon / norm
        mid_lon, mid_lat = (start['lon'] + end['lon']) / 2, (start['lat'] + end['lat']) / 2
        for side in (1, -1):
            if len(provider_routes) >= 3:
                break
            waypoint = f'{mid_lon + side * perp_lon * 0.75},{mid_lat + side * perp_lat * 0.75}'
            via_path = f"{start['lon']},{start['lat']};{waypoint};{end['lon']},{end['lat']}"
            via_data = get_json(f'{ORSRM}{via_path}?{params}')
            for candidate in via_data.get('routes', [])[:1]:
                distance_key = round(candidate['distance'] / 1000)
                if candidate['distance'] <= direct['distance'] * 1.75 and all(round(r['distance'] / 1000) != distance_key for r in provider_routes):
                    provider_routes.append(candidate)
                    break
        if len(provider_routes) < 3:
            raise ProviderError(f'The routing provider returned only {len(provider_routes)} distinct alternatives for these endpoints. Try a longer trip or different endpoints.')
        routes = [build_route(r, i, interval, departure, forecast_hour, load) for i, r in enumerate(provider_routes[:3])]
        routes.sort(key=route_sort_key)
        for i, route in enumerate(routes):
            route['recommended'] = i == 0
        return JsonResponse({'routes': routes, 'recommended_id': routes[0]['id'], 'origin': start, 'destination': end, 'interval_miles': interval, 'forecast_hour': forecast_hour, 'departure': departure.isoformat(), 'providers': {'routing': 'OSRM / OpenStreetMap', 'geocoding': 'Nominatim / OpenStreetMap', 'weather': 'Open-Meteo'}, 'notice': 'OSRM public routes use a general driving profile and are not truck restriction aware. Weather is forecast data, not road observations.'})
    except ProviderError as error:
        return JsonResponse({'error': str(error)}, status=502)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        return JsonResponse({'error': f'Invalid trip request: {error}'}, status=400)

@csrf_exempt
@require_POST
def assess_risk(request):
    try:
        data = json.loads(request.body)
        load = float(data['load_lb'])
        points = [{**point, 'risk': classify_weather(wind_mph=float(point['wind_mph']), rain_in_hr=float(point['rain_in_hr']), snow_in_hr=float(point['snow_in_hr']), load_lb=load)} for point in data['checkpoints']]
        return JsonResponse({'checkpoints': points})
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        return JsonResponse({'error': f'Invalid risk request: {error}'}, status=400)
