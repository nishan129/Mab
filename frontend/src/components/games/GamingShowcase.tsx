import { ArrowUpRight, Check } from 'lucide-react';
import './gamingShowcase.css';

const gameBanners = [
  { category: 'TABLE', title: 'Table Games', image: '/images/showcase/table-banner.webp' },
  { category: 'LOTTERY', title: 'Lottery', image: '/images/showcase/lottery-banner.webp' },
  { category: 'CRASH', title: 'Crash Games', image: '/images/showcase/flight-banner.webp' },
] as const;

type ShowcaseCategory = typeof gameBanners[number]['category'];
export const showcaseCategories = gameBanners.map(({ category }) => category);

export function GamingShowcase({ selectCategory, activeCategory }: {
  selectCategory?: (category: ShowcaseCategory) => void;
  activeCategory?: string;
}) {
  return <div className={`cx-ui gaming-showcase${selectCategory ? ' gaming-showcase-compact' : ''}`}
    role={selectCategory ? 'group' : 'navigation'} aria-label="Featured game categories">
    {gameBanners.map(({ category, title, image }) => {
      const selected = activeCategory === category;
      const content = <>
        <img src={image} alt="" width={960} height={640} loading="lazy" decoding="async" />
        <span>{title}{selectCategory ? selected && <Check size={15} aria-hidden="true" /> : <ArrowUpRight size={16} aria-hidden="true" />}</span>
      </>;
      return selectCategory
        ? <button className="gaming-banner" key={category} type="button" aria-pressed={selected}
            onClick={() => selectCategory(category)}>{content}</button>
        : <a className="gaming-banner" key={category} href={`/games#${category.toLowerCase()}`}>{content}</a>;
    })}
  </div>;
}
