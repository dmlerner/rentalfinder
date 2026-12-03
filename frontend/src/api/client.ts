import type { Apartment, ApartmentFilters } from '../types/apartment';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export class ApiError extends Error {
  status: number;
  statusText: string;

  constructor(message: string, status: number, statusText: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.statusText = statusText;
  }
}

async function fetchApi<T>(endpoint: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });

  if (!response.ok) {
    const errorText = await response.text();
    throw new ApiError(
      errorText || response.statusText,
      response.status,
      response.statusText
    );
  }

  return response.json();
}

export const apartmentsApi = {
  getAll: async (filters?: ApartmentFilters): Promise<Apartment[]> => {
    const params = new URLSearchParams();

    if (filters) {
      Object.entries(filters).forEach(([key, value]) => {
        if (value !== undefined && value !== null) {
          params.append(key, String(value));
        }
      });
    }

    const queryString = params.toString();
    const endpoint = `/api/apartments${queryString ? `?${queryString}` : ''}`;

    return fetchApi<Apartment[]>(endpoint);
  },

  getById: async (id: number): Promise<Apartment> => {
    return fetchApi<Apartment>(`/api/apartments/${id}`);
  },

  updateRating: async (id: number, rating: 1 | 2 | 3 | 4 | 5 | null): Promise<Apartment> => {
    return fetchApi<Apartment>(`/api/apartments/${id}/rating`, {
      method: 'PATCH',
      body: JSON.stringify({ rating }),
    });
  },

  updateState: async (id: number, listing_state: string | null): Promise<Apartment> => {
    return fetchApi<Apartment>(`/api/apartments/${id}/state`, {
      method: 'PATCH',
      body: JSON.stringify({ listing_state }),
    });
  },
};

export const healthApi = {
  check: async (): Promise<{ status: string }> => {
    return fetchApi<{ status: string }>('/health');
  },
};
