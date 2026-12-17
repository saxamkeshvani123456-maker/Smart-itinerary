import type {
  GalleryImage,
  ImageRetrievalResponse,
  RetrievedImage,
} from "../api/types";

function buildGalleryItem(index: number, prefix: string): GalleryImage {
  const num = index + 1;
  return {
    source: "automatic",
    provider: "wikimedia_commons",
    image_url: `https://upload.wikimedia.org/wikipedia/commons/0/0${num}/${prefix}_${num}.jpg`,
    thumbnail_url: `https://upload.wikimedia.org/wikipedia/commons/thumb/0/0${num}/${prefix}_${num}.jpg/640px-${prefix}_${num}.jpg`,
    image_title: `File:${prefix.replace(/_/g, " ")} View ${num}.jpg`,
    author: "Wikimedia Contributor",
    attribution: "Wikimedia Contributor. Wikimedia Commons",
    license_name: "CC BY-SA 4.0",
    license_url: "https://creativecommons.org/licenses/by-sa/4.0/",
    source_page: `https://commons.wikimedia.org/wiki/File:${prefix}_${num}.jpg`,
    file_page: `https://commons.wikimedia.org/wiki/File:${prefix}_${num}.jpg`,
    width: 1920,
    height: 1280,
  };
}

const fullEightGallery = Array.from({ length: 8 }, (_, index) =>
  buildGalleryItem(index, "Fushimi_Inari_Taisha"),
);

export const mockFoundAttractionImage: RetrievedImage = {
  destination_id: "dest-1",
  status: "found",
  source: "automatic",
  provider: "wikimedia_commons",
  image_url: fullEightGallery[0]!.image_url,
  thumbnail_url: fullEightGallery[0]!.thumbnail_url,
  image_title: fullEightGallery[0]!.image_title,
  author: fullEightGallery[0]!.author,
  attribution: fullEightGallery[0]!.attribution,
  license_name: fullEightGallery[0]!.license_name,
  license_url: fullEightGallery[0]!.license_url,
  source_page: fullEightGallery[0]!.source_page,
  file_page: fullEightGallery[0]!.file_page,
  width: 1920,
  height: 1280,
  gallery: fullEightGallery,
  manual_gallery: [],
};

export const mockPartialAttractionImage: RetrievedImage = {
  destination_id: "dest-partial-3",
  status: "found",
  source: "automatic",
  provider: "wikimedia_commons",
  image_url: buildGalleryItem(0, "Kinkakuji_Pavilion").image_url,
  thumbnail_url: buildGalleryItem(0, "Kinkakuji_Pavilion").thumbnail_url,
  image_title: "File:Kinkakuji Pavilion View 1.jpg",
  author: "Wikimedia Contributor",
  attribution: "Wikimedia Contributor. Wikimedia Commons",
  license_name: "CC BY-SA 4.0",
  license_url: "https://creativecommons.org/licenses/by-sa/4.0/",
  source_page: "https://commons.wikimedia.org/wiki/File:Kinkakuji_Pavilion_1.jpg",
  file_page: "https://commons.wikimedia.org/wiki/File:Kinkakuji_Pavilion_1.jpg",
  width: 1600,
  height: 1200,
  gallery: Array.from({ length: 3 }, (_, index) =>
    buildGalleryItem(index, "Kinkakuji_Pavilion"),
  ),
  manual_gallery: [],
};

export const mockSingleAttractionImage: RetrievedImage = {
  destination_id: "dest-single-1",
  status: "found",
  source: "automatic",
  provider: "wikipedia",
  image_url: buildGalleryItem(0, "Amer_Fort_Jaipur").image_url,
  thumbnail_url: buildGalleryItem(0, "Amer_Fort_Jaipur").thumbnail_url,
  image_title: "File:Amer Fort Jaipur View 1.jpg",
  author: "Wikipedia Contributor",
  attribution: "Wikipedia Contributor. Wikipedia",
  license_name: "CC0 1.0",
  license_url: "https://creativecommons.org/publicdomain/zero/1.0/",
  source_page: "https://commons.wikimedia.org/wiki/File:Amer_Fort_Jaipur_1.jpg",
  file_page: "https://commons.wikimedia.org/wiki/File:Amer_Fort_Jaipur_1.jpg",
  width: 1600,
  height: 1066,
  gallery: [buildGalleryItem(0, "Amer_Fort_Jaipur")],
  manual_gallery: [],
};

export const mockMissingAttractionImage: RetrievedImage = {
  destination_id: "dest-2",
  status: "missing",
  source: "automatic",
  gallery: [],
  manual_gallery: [],
};

export const mockUnavailableAttractionImage: RetrievedImage = {
  destination_id: "dest-3",
  status: "unavailable",
  source: "automatic",
  gallery: [],
  manual_gallery: [],
};

export const mockImageRetrievalResponse: ImageRetrievalResponse = {
  images: [
    mockFoundAttractionImage,
    mockPartialAttractionImage,
    mockSingleAttractionImage,
    mockMissingAttractionImage,
    mockUnavailableAttractionImage,
  ],
};
