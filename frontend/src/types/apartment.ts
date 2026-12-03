export interface Apartment {
  id: number;
  listing_id: string;
  source: string;
  title: string;
  address: string;
  city: string;
  state: string;
  zip_code: string;
  price: number;
  bedrooms: number;
  bathrooms: number;
  sqft: number | null;
  url: string;
  description?: string;
  amenities?: string;
  image_urls?: string;
  latitude: number;
  longitude: number;
  available_date?: string;
  noise_score?: number;
  noise_level?: string;
  traffic_score?: number;
  drive_time_minutes?: number;
  drive_distance_miles?: number;
  weather_high_avg?: number;
  weather_low_avg?: number;
  weather_precipitation_total?: number;
  weather_rainy_days?: number;
  created_at: string;
  updated_at: string;
  first_seen_date?: string;
  last_seen_date?: string;
  rating?: 1 | 2 | 3 | 4 | 5 | null;
  listing_state?: 'available' | 'contacted' | 'toured' | 'applied' | 'rejected' | 'removed' | null;
  notes?: string;
  rated_date?: string;
}

export interface ApartmentFilters {
  city?: string;
  min_price?: number;
  max_price?: number;
  min_bedrooms?: number;
  max_bedrooms?: number;
  min_bathrooms?: number;
  max_bathrooms?: number;
  min_sqft?: number;
  max_sqft?: number;
  max_noise_score?: number;
  rating_filter?: 1 | 2 | 3 | 4 | 5 | 'unrated';
  state_filter?: 'available' | 'contacted' | 'toured' | 'applied' | 'rejected' | 'removed';
}
