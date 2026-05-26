import React from 'react'
import ReactDOM from 'react-dom/client'
import { HashRouter } from 'react-router-dom'
import { InferenceStackProvider } from './context/InferenceStackContext'
import { OrgProvider } from './context/OrgContext'
import { AppProviders } from './app/AppProviders'
import ProductApp from './product/ProductApp'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <AppProviders>
      <HashRouter>
        <InferenceStackProvider>
          <OrgProvider>
            <ProductApp />
          </OrgProvider>
        </InferenceStackProvider>
      </HashRouter>
    </AppProviders>
  </React.StrictMode>,
)
