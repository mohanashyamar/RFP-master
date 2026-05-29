import { Navigate } from 'react-router-dom'

/** Legacy settings models route — catalog lives under vendor admin. */
export const ModelsPanel = () => <Navigate to="/admin/models" replace />
