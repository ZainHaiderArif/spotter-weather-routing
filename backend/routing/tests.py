from django.test import SimpleTestCase

from .risk import classify_weather, route_sort_key
from .views import sample_geometry


class WeatherRiskTests(SimpleTestCase):
    def risk(self, wind=0, rain=0, snow=0, load=0):
        return classify_weather(wind_mph=wind, rain_in_hr=rain, snow_in_hr=snow, load_lb=load)

    def test_wind_boundaries(self):
        self.assertEqual([self.risk(wind=n) for n in (24.9, 25, 35, 45, 55)], ['Low', 'Moderate', 'High', 'Severe', 'No Travel'])

    def test_rain_boundaries(self):
        self.assertEqual([self.risk(rain=n) for n in (.099, .10, .25, .50, 1, 1.01)], ['Low', 'Moderate', 'High', 'Severe', 'Severe', 'No Travel'])

    def test_snow_boundaries(self):
        self.assertEqual([self.risk(snow=n) for n in (.49, .5, 1, 2, 3, 3.01)], ['Low', 'Moderate', 'High', 'Severe', 'Severe', 'No Travel'])

    def test_load_overrides_use_strict_weight_thresholds(self):
        self.assertEqual(self.risk(wind=45, load=30000), 'Severe')
        self.assertEqual(self.risk(wind=45, load=30001), 'No Travel')
        self.assertEqual(self.risk(wind=35, load=40000), 'High')
        self.assertEqual(self.risk(wind=35, load=40001), 'Severe')

    def test_risk_uses_highest_weather_condition(self):
        self.assertEqual(self.risk(wind=20, rain=.3, snow=2.2), 'Severe')


class RouteLogicTests(SimpleTestCase):
    def test_route_sample_spacing_and_destination(self):
        points, length = sample_geometry([(0, 0), (1, 0)], 10)
        gaps = [points[0]['mile']] + [b['mile'] - a['mile'] for a, b in zip(points, points[1:])]
        self.assertTrue(all(gap <= 10 for gap in gaps))
        self.assertAlmostEqual(points[-1]['mile'], length, delta=.01)

    def test_recommendation_sort_priority(self):
        routes = [
            {'risk_miles': {'severe': 0, 'high': 40, 'average': 1.0}, 'duration_hours': 10},
            {'risk_miles': {'severe': 20, 'high': 0, 'average': .3}, 'duration_hours': 8},
            {'risk_miles': {'severe': 0, 'high': 0, 'average': .5}, 'duration_hours': 12},
            {'risk_miles': {'severe': 0, 'high': 0, 'average': .5}, 'duration_hours': 9},
        ]
        self.assertEqual(sorted(routes, key=route_sort_key), [routes[3], routes[2], routes[0], routes[1]])
