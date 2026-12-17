export interface LicensedLandingPhoto {
  id: string;
  src: string;
  width: number;
  height: number;
  alt: string;
  title: string;
  caption: string;
  chipLabel: string;
  photographer: string;
  licenseName: string;
  licenseUrl: string;
  sourceUrl: string;
}

export const HERO_SLIDES: readonly LicensedLandingPhoto[] = [
  {
    id: "amber-fort",
    src: "/images/landing/amber-fort-dawn.webp",
    width: 1920,
    height: 1024,
    alt: "Amber Fort in Jaipur overlooking Maota Lake in warm early morning light",
    title: "Amber Fort, Jaipur",
    caption: "Maota Lake & Aravalli Hills at sunrise",
    chipLabel: "Jaipur",
    photographer: "Jakub Hałun",
    licenseName: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0",
    sourceUrl:
      "https://commons.wikimedia.org/wiki/File:20191219_Amber_Fort,_Amer,_Jaipur_0951_9477.jpg",
  },
  {
    id: "udaipur",
    src: "/images/landing/udaipur-lake-pichola.webp",
    width: 1920,
    height: 1093,
    alt: "Lake Pichola and City Palace in Udaipur bathed in golden light",
    title: "Udaipur, Rajasthan",
    caption: "Lake Pichola & City Palace at twilight",
    chipLabel: "Udaipur",
    photographer: "Jakub Hałun",
    licenseName: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0",
    sourceUrl:
      "https://commons.wikimedia.org/wiki/File:20191207_City_Palace,_Udaipur_1701_7325.jpg",
  },
  {
    id: "himalayas",
    src: "/images/landing/himalayas-sunrise.webp",
    width: 1600,
    height: 870,
    alt: "Layered Himalayan mountain ridges catching warm sunrise light",
    title: "The Himalayas",
    caption: "Layered mountain ridges in morning mist",
    chipLabel: "Himalayas",
    photographer: "Koshy Koshy",
    licenseName: "CC BY 2.0",
    licenseUrl: "https://creativecommons.org/licenses/by/2.0",
    sourceUrl:
      "https://commons.wikimedia.org/wiki/File:Sunrise_in_the_Himalayas_(11096205714).jpg",
  },
  {
    id: "kyoto",
    src: "/images/landing/kyoto-kiyomizu-autumn.webp",
    width: 1920,
    height: 1121,
    alt: "Kiyomizu-dera wooden pagoda and illuminated autumn maples in Kyoto",
    title: "Kyoto, Japan",
    caption: "Historic wooden pagodas & autumn maples",
    chipLabel: "Kyoto",
    photographer: "Martin Falbisoner",
    licenseName: "CC BY-SA 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0",
    sourceUrl:
      "https://commons.wikimedia.org/wiki/File:Kiyomizu-dera,_Kyoto,_November_2016_-06.jpg",
  },
  {
    id: "amalfi",
    src: "/images/landing/amalfi-positano.webp",
    width: 1920,
    height: 1280,
    alt: "Positano coastal cliffs glowing at twilight along the Amalfi Coast",
    title: "Amalfi Coast, Italy",
    caption: "Cliffside villages above the Tyrrhenian Sea",
    chipLabel: "Amalfi",
    photographer: "JeCCo",
    licenseName: "CC BY 4.0",
    licenseUrl: "https://creativecommons.org/licenses/by/4.0",
    sourceUrl: "https://commons.wikimedia.org/wiki/File:Positano_Sunset.JPG",
  },
];

export const SAMPLE_ITINERARY_PHOTO: LicensedLandingPhoto = {
  id: "fushimi-inari",
  src: "/images/landing/fushimi-inari-torii.webp",
  width: 1920,
  height: 1280,
  alt: "Double path of vermilion torii gates at Fushimi Inari Taisha Shrine, Kyoto",
  title: "Fushimi Inari Taisha",
  caption: "Kyoto, Japan · Wikimedia Commons",
  chipLabel: "Kyoto",
  photographer: "Basile Morin",
  licenseName: "CC BY-SA 4.0",
  licenseUrl: "https://creativecommons.org/licenses/by-sa/4.0",
  sourceUrl:
    "https://commons.wikimedia.org/wiki/File:Double_torii_path_at_Fushimi_Inari_Taisha_Shrine,_Kyoto,_Japan.jpg",
};

export const WORLDWIDE_HORIZONS: readonly (LicensedLandingPhoto & {
  subtitle: string;
})[] = [
  {
    ...HERO_SLIDES[2]!,
    subtitle: "High-altitude passes & monastery valleys",
  },
  {
    ...HERO_SLIDES[3]!,
    subtitle: "Historic wooden temples & bamboo groves",
  },
  {
    ...HERO_SLIDES[4]!,
    subtitle: "Cliffside villages & Mediterranean terraces",
  },
];

export const ALL_LANDING_PHOTOS: readonly LicensedLandingPhoto[] = [
  ...HERO_SLIDES,
  SAMPLE_ITINERARY_PHOTO,
];
