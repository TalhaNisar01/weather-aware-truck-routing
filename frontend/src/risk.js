export const RISK_COLORS = ['#2e9e4f', '#e3c51c', '#ef8a17', '#d92b2b', '#6a0dad'];
export const RISK_LABELS = ['Low', 'Moderate', 'High', 'Severe', 'No Travel'];
export const ROUTE_COLORS = ['#2563eb', '#9333ea', '#0d9488'];

export function formatDuration(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.round((seconds % 3600) / 60);
  return hours ? `${hours}h ${minutes}m` : `${minutes}m`;
}

export function formatTime(iso) {
  return new Date(iso).toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
}
