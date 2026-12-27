import { type RefObject, useLayoutEffect, useRef, useState } from 'react';

/** The width of an element in pixels. Drawings use it, so their text keeps its size on every screen. */
export function useWidth<T extends Element>(start = 640): [RefObject<T | null>, number] {
  const box = useRef<T>(null);
  const [width, setWidth] = useState(start);
  useLayoutEffect(() => {
    const element = box.current;
    if (!element || typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(([entry]) => entry.contentRect.width > 0 && setWidth(Math.round(entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [box, width];
}
