/// <reference types="vite/client" />
// The page's own photos, from Wikimedia Commons and served with the app. Each licence asks for the
// author to be named, which the footer does. A new picture needs a line here.
import dalat from "./photos/dalat.jpg";
import danang from "./photos/danang.jpg";
import hero from "./photos/hero.jpg";
import hoian from "./photos/hoian.jpg";
import phuquoc from "./photos/phuquoc.jpg";

const page = (title: string) => `https://commons.wikimedia.org/wiki/File:${title}`;

export const PHOTOS = {
  hero: {
    src: hero,
    author: "Kuroczynski",
    license: "CC BY-SA 4.0",
    page: page("Da_Nang_china_Beach_2020_IMG_4009.jpg"),
  },
  dalat: {
    src: dalat,
    author: "ℍmoong",
    license: "CC BY 2.0",
    page: page("C%E1%BA%A7u_%C3%94ng_%C4%90%E1%BA%A1o,_th%C3%A1ng_11_n%C4%83m_2011_-_2.jpg"),
  },
  hoian: {
    src: hoian,
    author: "xiquinhosilva",
    license: "CC BY 2.0",
    page: page("11070-Hoi-An_(37158557533).jpg"),
  },
  danang: {
    src: danang,
    author: "Vivu Vietnam",
    license: "CC BY-SA 4.0",
    page: page("Aerial_view_of_the_Golden_Bridge,_Ba_Na_Hills,_Da_Nang,_Vietnam.jpg"),
  },
  phuquoc: {
    src: phuquoc,
    author: "Vivu Vietnam",
    license: "CC BY-SA 4.0",
    page: page("An_Thoi_fishing_harbour_Sunset_Town_Sun_World_Phu_Quoc_Vietnam.jpg"),
  },
};

export type Scene = Exclude<keyof typeof PHOTOS, "hero">;
