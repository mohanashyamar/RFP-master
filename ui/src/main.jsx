import React from 'react'
import ReactDOM from 'react-dom/client'
import { HashRouter } from 'react-router-dom'
import { InferenceStackProvider } from './context/InferenceStackContext'
import { AppProviders } from './app/AppProviders'
import ProductApp from './product/ProductApp'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <AppProviders>
      <HashRouter>
        <InferenceStackProvider>
          <ProductApp />
        </InferenceStackProvider>
      </HashRouter>
    </AppProviders>
  </React.StrictMode>,
)
