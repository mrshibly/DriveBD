import React from 'react';
import { Compass } from 'lucide-react';
import type { TranslationDict } from '../i18n/strings';
import type { CuratedMapItem } from '../lib/api';

export const CURATED_MAPS: CuratedMapItem[] = [
  {
    id: 'dhaka-chattogram',
    name: 'Dhaka–Chattogram Highway',
    map_name: 'Dhaka_Chattogram_Hwy',
    mode: 'road',
    corridor_half_width_m: 300,
    coordinates: [
      [90.5785, 23.6265],
      [90.6122, 23.6114],
      [90.6485, 23.5978],
    ],
    description_en: 'N1 four-lane highway corridor across Meghna',
    description_bn: 'মেঘনা সেতু সংলগ্ন N1 চার লেনের মহাসড়ক করিডোর',
  },
  {
    id: 'padma-bridge',
    name: 'Padma Bridge Expressway',
    map_name: 'Padma_Bridge_Exp',
    mode: 'road',
    corridor_half_width_m: 350,
    coordinates: [
      [90.2645, 23.4792],
      [90.2621, 23.4465],
      [90.2588, 23.4135],
    ],
    description_en: 'Iconic 6.15 km Padma Multipurpose Bridge & approaches',
    description_bn: 'পদ্মা বহুমুখী সেতু ও সংযোগ এক্সপ্রেসওয়ে',
  },
  {
    id: 'hatirjheel',
    name: 'Hatirjheel',
    map_name: 'Hatirjheel_Dhaka',
    mode: 'area',
    corridor_half_width_m: 300,
    coordinates: [
      [90.3945, 23.7705],
      [90.4225, 23.7705],
      [90.4225, 23.7485],
      [90.3945, 23.7485],
    ],
    description_en: 'Urban lakefront loop, overpasses & bridges in central Dhaka',
    description_bn: 'ঢাকার কেন্দ্রে হাতিরঝিল লেক ও ওভারপাস এলাকা',
  },
  {
    id: 'marine-drive',
    name: "Marine Drive Cox's Bazar",
    map_name: 'Marine_Drive_Cox',
    mode: 'road',
    corridor_half_width_m: 300,
    coordinates: [
      [91.9845, 21.4125],
      [92.0085, 21.3765],
      [92.0325, 21.3395],
    ],
    description_en: 'Scenic coastal road along the Bay of Bengal',
    description_bn: 'বঙ্গোপসাগরের তীর ঘেঁষে কক্সবাজার মেরিন ড্রাইভ',
  },
  {
    id: 'dhaka-airport-road',
    name: 'Dhaka Airport Road',
    map_name: 'Dhaka_Airport_Rd',
    mode: 'road',
    corridor_half_width_m: 300,
    coordinates: [
      [90.4025, 23.7935],
      [90.4075, 23.8215],
      [90.4085, 23.8495],
    ],
    description_en: 'Fast multi-lane arterial from Banani to Hazrat Shahjalal Airport',
    description_bn: 'বনানী থেকে হযরত শাহজালাল বিমানবন্দর সড়ক',
  },
];

interface CuratedMapsProps {
  t: TranslationDict;
  lang: 'en' | 'bn';
  items?: CuratedMapItem[];
  onSelectPreset: (item: CuratedMapItem) => void;
}

export const CuratedMaps: React.FC<CuratedMapsProps> = ({
  t,
  lang,
  items = CURATED_MAPS,
  onSelectPreset,
}) => {
  return (
    <section className="card">
      <div className="section-header">
        <h2 className="section-title">
          <Compass size={18} />
          <span>{t.curatedTitle}</span>
        </h2>
        <p className="helper-text">{t.curatedSubtitle}</p>
      </div>

      <div className="curated-list">
        {items.map((item) => (
          <div key={item.id} className="curated-item">
            <div className="curated-info">
              <strong>{item.name}</strong>
              <span className="helper-text">
                {lang === 'bn' ? item.description_bn : item.description_en}
              </span>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onSelectPreset(item)}
            >
              {t.loadPreset}
            </button>
          </div>
        ))}
      </div>
    </section>
  );
};
