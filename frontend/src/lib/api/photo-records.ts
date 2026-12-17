import type { GalleryImage } from "./types";

export interface PhotoRecord {
  id: string;
  src: string;
  thumbnailSrc?: string;
  alt: string;
  source: GalleryImage["source"];
  imageTitle?: string | null;
  author?: string | null;
  attribution?: string | null;
  licenseName?: string | null;
  licenseUrl?: string | null;
  sourcePage?: string | null;
  filePage?: string | null;
  width?: number | null;
  height?: number | null;
}
