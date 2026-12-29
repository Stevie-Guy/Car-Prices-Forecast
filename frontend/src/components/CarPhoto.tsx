import { useEffect, useState } from 'react';
import { normalize } from '../form';
import { Icon } from './Icon';

export interface CarImage { name: string; image: string; width: number; height: number; author: string; license: string; license_url: string; source_url: string }
type Images = Map<string, CarImage>;

// Lista fotografiilor și a autorilor se încarcă separat, o singură dată, la prima folosire.
let cache: Images | null = null;
let pending: Promise<Images> | null = null;
const key = (make: string, model: string) => `${normalize(make)}|${normalize(model)}`;
function loadImages() {
  pending ??= import('../carImages.json').then(module => {
    cache = new Map(Object.entries(module.default as Record<string, Omit<CarImage, 'name'>>).map(([name, image]) => {
      const [make, model] = name.split('|');
      return [key(make, model), { ...image, name: `${make} ${model}` }];
    }));
    return cache;
  });
  return pending;
}
export function useCarImages() {
  const [images, setImages] = useState(cache);
  useEffect(() => { if (!images) void loadImages().then(setImages); }, [images]);
  return images;
}

/** Fotografia ilustrativă a modelului, cu autorul și licența; o siluetă când nu avem fotografie. */
export function CarPhoto({ make, model }: { make: string; model: string }) {
  const images = useCarImages();
  const [broken, setBroken] = useState<string | null>(null);
  const photo = images?.get(key(make, model));
  const visible = photo && broken !== photo.image;
  // <span>, nu <figure>: fotografia stă și în carduri care sunt butoane.
  return <span className="car-photo">
    {visible ? <>
      <img src={`/cars/${photo.image}`} width={photo.width} height={photo.height} alt="" loading="lazy" decoding="async" onError={() => setBroken(photo.image)} />
      <span className="car-photo-credit" aria-hidden="true">Foto: {photo.author} · {photo.license}</span>
    </> : images && <Icon name="car" size={44} />}
  </span>;
}
