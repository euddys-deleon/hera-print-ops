/* Iconos de línea de la navegación móvil, dibujados sobre una cuadrícula de 24 y trazo de 1,7. */
const PATHS = {
  panel: <><path d="M4 13a8 8 0 1 1 16 0" /><path d="m12 13 4-4" /><path d="M4 18h16" /></>,
  queue: <><path d="M4 19h16M6 15h12M8 11h8" /><path d="M12 3v4m-2-2 2 2 2-2" /></>,
  requests: <><path d="M6 3h9l4 4v14H6z" /><path d="M9 12h7M9 16h5" /></>,
  printer: <><path d="M4 4h16v16H4z" /><path d="M4 8h16M12 8v3M8 16h8" /></>,
  spool: <><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="12" r="3" /><path d="M20.5 12v7" /></>,
  add: <path d="M12 5v14M5 12h14" />,
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
} as const;
export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 22 }: { name: IconName; size?: number }) {
  return (
    <svg aria-hidden viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      {PATHS[name]}
    </svg>
  );
}
