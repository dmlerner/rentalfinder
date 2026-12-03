import { QueryClient, QueryClientProvider, useMutation, useQueryClient } from '@tanstack/react-query';
import { useApartments } from './hooks/useApartments';
import { apartmentsApi } from './api/client';
import type { Apartment } from './types/apartment';

type Rating = 1 | 2 | 3 | 4 | 5 | null;
type ListingState = 'available' | 'contacted' | 'toured' | 'applied' | 'rejected' | 'removed' | null;

const RATING_OPTIONS: Rating[] = [null, 1, 2, 3, 4, 5];
const STATE_OPTIONS: ListingState[] = [null, 'available', 'contacted', 'toured', 'applied', 'rejected', 'removed'];

// Color coding: 1=red to 5=green
function getRatingColor(rating: Rating): string {
  if (rating === null) return 'bg-gray-100';
  const colors: Record<number, string> = {
    1: 'bg-red-400',
    2: 'bg-orange-300',
    3: 'bg-yellow-200',
    4: 'bg-lime-300',
    5: 'bg-green-400',
  };
  return colors[rating] || 'bg-gray-100';
}

// Color coding for state: progress-based with red for negative outcomes
function getStateColor(state: ListingState): string {
  if (state === null) return 'bg-gray-100';
  const colors: Record<string, string> = {
    'available': 'bg-yellow-200',    // early - neutral
    'contacted': 'bg-lime-200',      // progressing
    'toured': 'bg-green-300',        // good progress
    'applied': 'bg-green-500 text-white', // great progress
    'rejected': 'bg-red-400 text-white',  // negative outcome
    'removed': 'bg-red-300',         // gone/unavailable
  };
  return colors[state] || 'bg-gray-100';
}

function formatState(state: ListingState): string {
  if (state === null) return '-';
  return state.charAt(0).toUpperCase() + state.slice(1);
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

function ApartmentsList() {
  const { data: apartments, isLoading, error } = useApartments();
  const queryClient = useQueryClient();

  const updateRating = useMutation({
    mutationFn: ({ id, rating }: { id: number; rating: Rating }) =>
      apartmentsApi.updateRating(id, rating),
    onMutate: async ({ id, rating }) => {
      await queryClient.cancelQueries({ queryKey: ['apartments'] });
      const prev = queryClient.getQueryData<Apartment[]>(['apartments']);
      queryClient.setQueryData<Apartment[]>(['apartments'], (old) =>
        old?.map((apt) => (apt.id === id ? { ...apt, rating } : apt))
      );
      return { prev };
    },
    onError: (_err, _vars, context) => {
      if (context?.prev) queryClient.setQueryData(['apartments'], context.prev);
    },
  });

  const updateState = useMutation({
    mutationFn: ({ id, listing_state }: { id: number; listing_state: ListingState }) =>
      apartmentsApi.updateState(id, listing_state),
    onMutate: async ({ id, listing_state }) => {
      await queryClient.cancelQueries({ queryKey: ['apartments'] });
      const prev = queryClient.getQueryData<Apartment[]>(['apartments']);
      queryClient.setQueryData<Apartment[]>(['apartments'], (old) =>
        old?.map((apt) => (apt.id === id ? { ...apt, listing_state } : apt))
      );
      return { prev };
    },
    onError: (_err, _vars, context) => {
      if (context?.prev) queryClient.setQueryData(['apartments'], context.prev);
    },
  });

  if (isLoading) {
    return <div className="p-4 text-gray-600">Loading apartments...</div>;
  }

  if (error) {
    return (
      <div className="p-4 text-red-600">
        Error loading apartments: {error.message}
      </div>
    );
  }

  return (
    <div className="p-4">
      <h1 className="text-2xl font-bold mb-4">Rental Finder</h1>
      <div className="text-gray-600 mb-4">
        Found {apartments?.length || 0} apartments
      </div>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse border border-gray-300">
          <thead>
            <tr className="bg-gray-100">
              <th className="border border-gray-300 px-3 py-2 text-center font-semibold">
                Rating
              </th>
              <th className="border border-gray-300 px-3 py-2 text-center font-semibold">
                State
              </th>
              <th className="border border-gray-300 px-3 py-2 text-left font-semibold">
                Title
              </th>
              <th className="border border-gray-300 px-3 py-2 text-left font-semibold">
                Location
              </th>
              <th className="border border-gray-300 px-3 py-2 text-right font-semibold">
                Price
              </th>
              <th className="border border-gray-300 px-3 py-2 text-center font-semibold">
                Beds
              </th>
              <th className="border border-gray-300 px-3 py-2 text-center font-semibold">
                Baths
              </th>
              <th className="border border-gray-300 px-3 py-2 text-right font-semibold">
                Sqft
              </th>
              <th className="border border-gray-300 px-3 py-2 text-center font-semibold">
                Noise
              </th>
            </tr>
          </thead>
          <tbody>
            {apartments?.map((apt) => (
              <tr
                key={apt.id}
                className="hover:bg-blue-50 cursor-pointer transition-colors"
              >
                <td className={`border border-gray-300 px-2 py-1 ${getRatingColor(apt.rating ?? null)}`}>
                  <select
                    value={apt.rating ?? ''}
                    onChange={(e) => {
                      const val = e.target.value;
                      const rating: Rating = val === '' ? null : (parseInt(val) as 1 | 2 | 3 | 4 | 5);
                      updateRating.mutate({ id: apt.id, rating });
                    }}
                    className="w-full bg-transparent border-none cursor-pointer text-center font-medium"
                    onClick={(e) => e.stopPropagation()}
                  >
                    {RATING_OPTIONS.map((r) => (
                      <option key={r ?? 'none'} value={r ?? ''}>
                        {r ?? '-'}
                      </option>
                    ))}
                  </select>
                </td>
                <td className={`border border-gray-300 px-2 py-1 ${getStateColor(apt.listing_state ?? null)}`}>
                  <select
                    value={apt.listing_state ?? ''}
                    onChange={(e) => {
                      const val = e.target.value;
                      const listing_state: ListingState = val === '' ? null : (val as ListingState);
                      updateState.mutate({ id: apt.id, listing_state });
                    }}
                    className="w-full bg-transparent border-none cursor-pointer text-center font-medium"
                    onClick={(e) => e.stopPropagation()}
                  >
                    {STATE_OPTIONS.map((s) => (
                      <option key={s ?? 'none'} value={s ?? ''}>
                        {formatState(s)}
                      </option>
                    ))}
                  </select>
                </td>
                <td className="border border-gray-300 px-3 py-2">
                  <a
                    href={apt.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-blue-600 hover:underline font-medium"
                  >
                    {apt.title}
                  </a>
                </td>
                <td className="border border-gray-300 px-3 py-2 text-sm">
                  <div>{apt.address}</div>
                  <div className="text-gray-600">
                    {apt.city}, {apt.state} {apt.zip_code}
                  </div>
                </td>
                <td className="border border-gray-300 px-3 py-2 text-right font-semibold">
                  ${apt.price.toLocaleString()}/mo
                </td>
                <td className="border border-gray-300 px-3 py-2 text-center">
                  {apt.bedrooms}
                </td>
                <td className="border border-gray-300 px-3 py-2 text-center">
                  {apt.bathrooms}
                </td>
                <td className="border border-gray-300 px-3 py-2 text-right">
                  {apt.sqft ? apt.sqft.toLocaleString() : '-'}
                </td>
                <td className="border border-gray-300 px-3 py-2 text-center">
                  {apt.noise_score || '-'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <div className="min-h-screen bg-white">
        <ApartmentsList />
      </div>
    </QueryClientProvider>
  );
}

export default App;
