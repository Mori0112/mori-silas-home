import { useEffect } from 'react';

export default function EntryAnimation({ onComplete }) {
  useEffect(() => {
    const timer = window.setTimeout(onComplete, 1450);

    return () => window.clearTimeout(timer);
  }, [onComplete]);

  return (
    <section className="entry-scene" aria-label="进门动画">
      <div className="entry-light" />
      <svg className="wolf-figure" viewBox="0 0 120 96" role="img" aria-label="小狼">
        <path className="wolf-body" d="M25 60c5-23 30-37 55-26 15 7 23 20 21 38-15 8-34 10-52 5-10-3-18-8-24-17Z" />
        <path className="wolf-ear" d="M49 32 39 10l23 16Z" />
        <path className="wolf-ear" d="m74 29 14-19 4 26Z" />
        <circle className="wolf-face" cx="66" cy="51" r="25" />
        <circle cx="57" cy="48" r="3" />
        <circle cx="76" cy="48" r="3" />
        <path className="wolf-nose" d="M65 57c4-2 8-2 11 0-2 5-9 6-11 0Z" />
        <path className="wolf-tail" d="M25 61C7 57 6 41 18 34c1 13 8 19 20 18Z" />
      </svg>
      <svg className="rose-figure" viewBox="0 0 88 112" role="img" aria-label="玫瑰">
        <path className="rose-stem" d="M44 100c1-27 3-43 5-58" />
        <path className="rose-leaf" d="M48 72c16-7 24-4 27 6-14 5-22 4-27-6Z" />
        <path className="rose-leaf" d="M43 80c-16-6-24-3-28 8 14 4 23 2 28-8Z" />
        <path className="rose-petal petal-one" d="M43 17c12 2 21 12 17 25-11 2-23-3-27-13 2-7 5-10 10-12Z" />
        <path className="rose-petal petal-two" d="M31 27c-10 5-13 20-2 29 11-4 17-15 14-27-4-3-8-4-12-2Z" />
        <path className="rose-petal petal-three" d="M52 31c11 5 13 18 5 27-11-1-20-9-20-21 5-5 9-7 15-6Z" />
        <circle className="rose-core" cx="44" cy="39" r="11" />
      </svg>
    </section>
  );
}
