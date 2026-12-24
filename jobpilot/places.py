"""City names that mean the same place, so "bangalore" also finds "Bengaluru"."""

SAME_CITY = [
    {"bangalore", "bengaluru"},
    {"bombay", "mumbai"},
    {"gurgaon", "gurugram"},
    {"madras", "chennai"},
]


def city_names(city: str) -> set[str]:
    city = city.strip().lower()
    return next((names for names in SAME_CITY if city in names), {city})
