/** Shared NavLink class for organization and library section tabs. */
export const studioNavTabClass = ({ isActive }) =>
  `px-3 py-1.5 rounded-lg text-sm whitespace-nowrap ${
    isActive ? 'bg-indigo-50 text-indigo-800 font-medium' : 'text-slate-700 hover:bg-slate-100'
  }`
