import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import { InferenceStackProvider } from './context/InferenceStackContext'
import { LibraryProvider } from './context/LibraryContext'
import { OrgProvider } from './context/OrgContext'
import { AppProviders } from './app/AppProviders'
import { initOrgFromRoute } from './lib/active-org-id'
import ProductApp from './product/ProductApp'
import './index.css'

initOrgFromRoute()

/** Opt into React Router v7 behavior early (silences v6 future-flag console warnings). */
const routerFuture = {
  v7_startTransition: true,
  v7_relativeSplatPath: true,
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <AppProviders>
      <BrowserRouter future={routerFuture}>
        <AuthProvider>
          <InferenceStackProvider>
            <OrgProvider>
              <LibraryProvider>
                <ProductApp />
              </LibraryProvider>
            </OrgProvider>
          </InferenceStackProvider>
        </AuthProvider>
      </BrowserRouter>
    </AppProviders>
  </React.StrictMode>,
)
