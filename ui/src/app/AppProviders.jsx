import PropTypes from 'prop-types'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ReactQueryDevtools } from '@tanstack/react-query-devtools'
import { Toaster } from 'sonner'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

export const AppProviders = ({ children }) => (
  <QueryClientProvider client={queryClient}>
    {children}
    <Toaster position="top-right" richColors closeButton />
    <ReactQueryDevtools initialIsOpen={false} />
  </QueryClientProvider>
)

AppProviders.propTypes = {
  children: PropTypes.node.isRequired,
}
