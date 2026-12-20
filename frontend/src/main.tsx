import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import Elder from './pages/Elder'
import Family from './pages/Family'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/elder/:id" element={<Elder />} />
        <Route path="/family/:id" element={<Family />} />
        <Route path="*" element={<Navigate to="/family/sharma" replace />} />
      </Routes>
    </BrowserRouter>
  </React.StrictMode>,
)
