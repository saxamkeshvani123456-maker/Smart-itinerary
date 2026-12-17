"use client";

import { useRef } from "react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { ensureGsapRegistered } from "@/lib/motion/gsap-choreography";

export function useCompassChoreography() {
  const root = useRef<HTMLDivElement>(null);
  ensureGsapRegistered();
  useGSAP(() => {
    const element = root.current;
    if (!element) return;
    const media = gsap.matchMedia();
    media.add("(prefers-reduced-motion: no-preference)", () => {
      const entrance = gsap.timeline({ defaults: { ease: "power3.out" } });
      entrance
        .fromTo("[data-compass-face]", { scale: 0.93, opacity: 0.5 }, { scale: 1, opacity: 1, duration: 0.66 }, 0)
        .fromTo("[data-compass-ring]", { opacity: 0 }, { opacity: 1, stagger: 0.07, duration: 0.48 }, 0.08)
        .fromTo("[data-compass-headline]", { clipPath: "inset(0 0 18% 0)", y: 8 }, { clipPath: "inset(0 0 0% 0)", y: 0, duration: 0.55 }, 0.12)
        .fromTo("[data-compass-support]", { y: 5 }, { y: 0, duration: 0.48 }, 0.23);
      const needle = gsap.to("[data-compass-needle]", {
        rotation: 20, svgOrigin: "80 80", duration: 4.5, repeat: -1, yoyo: true, ease: "sine.inOut",
      });
      const visibility = () => {
        entrance.paused(document.hidden);
        needle.paused(document.hidden);
        element.dataset.hidden = String(document.hidden);
      };
      visibility();
      document.addEventListener("visibilitychange", visibility);
      return () => {
        document.removeEventListener("visibilitychange", visibility);
        entrance.kill();
        needle.kill();
        delete element.dataset.hidden;
      };
    }, element);
    return () => media.revert();
  }, { scope: root });
  return root;
}

export function Compass() {
  return <svg className="journey-compass" viewBox="0 0 160 160" fill="none" aria-hidden="true">
    <g data-compass-face className="origin-center">
      <circle cx="80" cy="80" r="74" fill="#FEFCF6" stroke="#CF9874" strokeWidth="1.5" />
      <circle data-compass-ring cx="80" cy="80" r="69" fill="none" stroke="#183E35" strokeOpacity=".18" />
      <circle data-compass-ring cx="80" cy="80" r="64" fill="none" stroke="#CF9874" strokeWidth="1.5" strokeDasharray="1 3.2" />
      <circle data-compass-ring cx="80" cy="80" r="49" fill="none" stroke="#183E35" strokeOpacity=".26" />
      <path d="M80 35v90M35 80h90M48 48l64 64m0-64-64 64" stroke="#183E35" strokeOpacity=".14" />
      <g fill="#183E35" textAnchor="middle" className="font-headline" fontSize="10">
        <text x="80" y="27" fontWeight="700">N</text>
        <text x="80" y="139">S</text>
        <text x="135" y="84">E</text>
        <text x="25" y="84">W</text>
      </g>
      <g data-compass-needle>
        <g transform="rotate(12 80 80)">
          <path d="m80 35 7 45-7-5-7 5Z" fill="#CF9874" />
          <path d="m80 125 7-45-7 5-7-5Z" fill="#183E35" />
          <circle cx="80" cy="80" r="4.5" fill="#202522" />
        </g>
      </g>
    </g>
  </svg>;
}

export function MountainBackdrop() {
  return <svg className="absolute inset-0 h-full w-full pointer-events-none" viewBox="0 0 1440 800" fill="none" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <path d="M0 640L220 470 420 560 690 380 940 530 1200 410 1440 570V800H0Z" fill="#EAE7DF" fillOpacity=".64" />
    <path d="M0 700L280 560 540 650 820 490 1100 620 1440 510V800H0Z" fill="#B9C7AC" fillOpacity=".24" />
    <path d="M-40 340C260 220 520 420 740 310S1220 330 1480 210" stroke="#CF9874" strokeOpacity=".63" strokeDasharray="4 8" />
    <path d="M-40 460C310 380 610 510 880 410S1290 420 1480 350" stroke="#183E35" strokeOpacity=".25" strokeDasharray="3 7" />
  </svg>;
}
