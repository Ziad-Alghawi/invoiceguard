import { Hero } from "@/components/landing/hero";
import {
  CallToAction,
  Connections,
  Formats,
  Principles,
  Steps,
  Tests,
} from "@/components/landing/sections";
import { SiteFooter } from "@/components/landing/site-footer";
import { SiteHeader } from "@/components/landing/site-header";

/** The landing page (ADR-042, ADR-043). Nothing on it loads from another site. */
export default function Home() {
  return (
    <>
      <SiteHeader />
      <main className="flex-1">
        <Hero />
        <Formats />
        <Steps />
        <Connections />
        <Principles />
        <Tests />
        <CallToAction />
      </main>
      <SiteFooter />
    </>
  );
}
