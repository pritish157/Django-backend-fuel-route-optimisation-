# Fuel Route Optimization Backend

A Django-based backend API for optimizing fuel routes by finding the cheapest fuel stations along a driving route.

## Features

- Route optimization between two locations
- Fuel station recommendations based on price and proximity
- Integration with OpenRouteService for routing
- Geocoding for location resolution
- Fuel price data processing

## Setup

1. Clone the repository:
   ```bash
   git clone https://github.com/pritish157/Django-backend-fuel-route-optimisation-.git
   cd fuel_optimizer_project
   ```

2. Create a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirments.txt
   ```

4. Set up environment variables:
   - Copy `.env.example` to `.env` and fill in your API keys
   - Required: `ORS_API_KEY` for OpenRouteService

5. Run migrations:
   ```bash
   python manage.py migrate
   ```

6. Preprocess fuel data:
   ```bash
   python preprocess_fuel_data.py
   ```

7. Run the server:
   ```bash
   python manage.py runserver
   ```

## API Usage

### Optimize Route

**POST** `/api/optimize-route/`

Request body:
```json
{
  "start": "New York, NY",
  "end": "Boston, MA"
}
```

Response includes route details, fuel plan, and recommended stations.

## Testing

Run tests with:
```bash
python manage.py test
```

## License

MIT License