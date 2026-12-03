import { useQuery } from '@tanstack/react-query';
import { apartmentsApi } from '../api/client';
import type { ApartmentFilters } from '../types/apartment';

export function useApartments(filters?: ApartmentFilters) {
  return useQuery({
    queryKey: ['apartments', filters],
    queryFn: () => apartmentsApi.getAll(filters),
    staleTime: 5 * 60 * 1000, // 5 minutes
  });
}

export function useApartment(id: number) {
  return useQuery({
    queryKey: ['apartment', id],
    queryFn: () => apartmentsApi.getById(id),
    enabled: !!id,
  });
}
