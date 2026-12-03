# Rental Finder Frontend

React + TypeScript + Vite frontend for the Rental Finder application.

## Prerequisites

- Node.js >= 22.0.0
- npm >= 10.0.0

## Setup

1. Install dependencies:
   ```bash
   npm install
   ```

2. Create `.env` file from template:
   ```bash
   cp .env.example .env
   ```

3. Configure environment variables in `.env`:
   ```
   VITE_API_URL=http://localhost:8000
   ```

## Development

Start the development server:
```bash
npm run dev
```

The app will be available at `http://localhost:5173`

## Building

Build for production:
```bash
npm run build
```

Preview production build:
```bash
npm run preview
```

## Project Structure

```
src/
├── api/          # API client and HTTP utilities
├── components/   # Reusable React components
├── hooks/        # Custom React hooks
├── lib/          # Utility functions and helpers
├── pages/        # Page components (routes)
├── types/        # TypeScript type definitions
├── App.tsx       # Main application component
└── main.tsx      # Application entry point
```

## Technology Stack

- **React 19** - UI library
- **TypeScript** - Type safety
- **Vite** - Build tool and dev server
- **TanStack Query** - Server state management
- **Tailwind CSS** - Styling
- **ESLint** - Code linting

## Best Practices

- **Node Version**: Use `.nvmrc` to lock Node version (run `nvm use` if using nvm)
- **Code Quality**: Run `npm run lint` before committing
- **Type Safety**: All components and functions should be properly typed
