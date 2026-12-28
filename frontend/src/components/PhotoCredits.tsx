import { useCarImages } from './CarPhoto';

/** Autorii și licențele fotografiilor, cum cer licențele Creative Commons. */
export function PhotoCredits() {
  const images = useCarImages();
  const names = images ? [...images.values()].sort((a, b) => a.image.localeCompare(b.image)) : [];
  return <>
    <div className="page-heading"><h1>Credite foto</h1></div>
    <section className="panel credits-panel" aria-busy={!images}>
      <p>Fotografiile modelelor provin de pe Wikimedia Commons și au rol ilustrativ: generația, culoarea și dotările pot diferi de mașinile din anunțuri. Au fost micșorate, convertite în WebP și pot apărea decupate în pagină. Fiecare rămâne sub licența ei.</p>
      <ul className="credits-list">{names.map(photo => <li key={photo.image}>
        <a href={photo.source_url} target="_blank" rel="noopener noreferrer">{photo.name}</a>
        <span>{photo.author}</span>
        {photo.license_url ? <a href={photo.license_url} target="_blank" rel="noopener noreferrer">{photo.license}</a> : <span>{photo.license}</span>}
      </li>)}</ul>
    </section>
  </>;
}
