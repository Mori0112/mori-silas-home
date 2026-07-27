const ICON_PATHS = {
  note: ['M5 4h14v16H5z', 'M8 8h8', 'M8 12h8', 'M8 16h5'],
  search: ['M11 18a7 7 0 1 1 0-14 7 7 0 0 1 0 14Z', 'm16 16 4 4'],
  image: ['M4 5h16v14H4z', 'm7 13 4-5 3 3 2-2 3 4', 'M8 9h.01'],
  file: ['M6 3h8l4 4v14H6z', 'M14 3v5h5'],
  heart: ['M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10Z'],
  bell: ['M6 15v-4a6 6 0 0 1 12 0v4l2 3H4z', 'M10 21h4'],
  user: ['M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8Z', 'M4 21a8 8 0 0 1 16 0'],
  smile: ['M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z', 'M8 10h.01', 'M16 10h.01', 'M8 14c1 2 7 2 8 0'],
  moon: ['M20 14.5A8 8 0 0 1 9.5 4a7 7 0 1 0 10.5 10.5Z'],
  coffee: ['M5 8h11v6a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4Z', 'M16 10h2a2 2 0 0 1 0 4h-2', 'M7 3v2', 'M11 3v2'],
  book: ['M4 5a3 3 0 0 1 3-2h13v16H7a3 3 0 0 0-3 3Z', 'M4 5v17'],
  edit: ['M4 20h4L19 9l-4-4L4 16z', 'M13 7l4 4'],
  copy: ['M8 8h11v11H8z', 'M5 16H4V4h12v1'],
  quote: ['M8 11H5c0-3 1-5 4-6', 'M17 11h-3c0-3 1-5 4-6'],
  star: ['m12 3 3 6 6 .8-4.5 4.4 1.2 6.8L12 17l-6.7 3.2 1.2-6.8L2 9.8 8 9z'],
  undo: ['M9 7 4 12l5 5', 'M5 12h9a5 5 0 0 1 0 10h-2'],
  trash: ['M4 7h16', 'M9 7V4h6v3', 'M7 7l1 14h8l1-14'],
  refresh: ['M20 12a8 8 0 0 0-14-5l-2 2', 'M4 4v5h5', 'M4 12a8 8 0 0 0 14 5l2-2', 'M20 20v-5h-5'],
  arrow: ['M9 18l6-6-6-6'],
  plus: ['M12 5v14', 'M5 12h14'],
  plane: ['M3 11 21 3l-6 18-4-7-8-3Z', 'm11 3-3 4'],
  stop: ['M7 7h10v10H7z'],
  check: ['m5 12 4 4L19 6'],
  close: ['M6 6l12 12', 'M18 6 6 18'],
};

export default function LineIcon({ name, className = '', size = 18 }) {
  const paths = ICON_PATHS[name] ?? ICON_PATHS.note;

  return (
    <svg className={`line-icon ${className}`} width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      {paths.map((path) => (
        <path key={path} d={path} />
      ))}
    </svg>
  );
}
