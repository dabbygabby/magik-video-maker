import "@/styles/globals.css";
import { useState } from "react";
import type { AppProps } from "next/app";
import Head from "next/head";
import { Geist, Geist_Mono } from "next/font/google";
import { QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
import { AppShell } from "@/components/app-shell";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { makeQueryClient } from "@/lib/query/client";

const sans = Geist({ subsets: ["latin"] });
const mono = Geist_Mono({ subsets: ["latin"] });
const FONT_VARS = `:root{--font-sans:${sans.style.fontFamily};--font-geist-mono:${mono.style.fontFamily}}`;

export default function App({ Component, pageProps }: AppProps) {
  const [queryClient] = useState(makeQueryClient);
  return (
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem>
      <QueryClientProvider client={queryClient}>
        <TooltipProvider>
          <Head>
            <title>ReelGen studio</title>
            {/* globals.css reads these; set on :root so portalled sheets and toasts get the font too */}
            <style dangerouslySetInnerHTML={{ __html: FONT_VARS }} />
          </Head>
          <AppShell>
            <Component {...pageProps} />
          </AppShell>
          <Toaster />
        </TooltipProvider>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
