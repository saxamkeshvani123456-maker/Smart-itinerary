import "material-symbols/outlined.css";
import type { Metadata, Viewport } from "next";
import { Inter, Playfair_Display } from "next/font/google";
import { MotionProvider } from "@/components/motion/motion-primitives";
import { EditorialToaster, EditorialTooltipProvider } from "@/components/ui/feedback";
import "./globals.css";

const playfairDisplay = Playfair_Display({
  subsets: ["latin"],
  weight: ["500", "600"],
  variable: "--font-playfair-display",
  display: "swap",
});

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-inter",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Smart Itinerary — The Cinematic Travel Journal",
  description:
    "An editorial travel planning platform pairing thoughtful multi-destination itineraries with authentic destination photography.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: "#F7F5EF",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${playfairDisplay.variable} ${inter.variable}`}
    >
      <body className="min-h-dvh bg-surface text-on-surface font-sans antialiased selection:bg-primary-container selection:text-on-primary-container">
        <MotionProvider>
          <EditorialTooltipProvider>
            {children}
            <EditorialToaster />
          </EditorialTooltipProvider>
        </MotionProvider>
      </body>
    </html>
  );
}
