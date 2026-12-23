"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

export type ThemeMode = "dark" | "light";

export interface ChartPalette {
  teal: string;
  blue: string;
  success: string;
  warning: string;
  error: string;
  grid: string;
  axis: string;
  tooltipBg: string;
  tooltipBorder: string;
  tooltipText: string;
  neutral: string;
}

interface ThemeContextValue {
  theme: ThemeMode;
  toggleTheme: () => void;
  chart: ChartPalette;
}

const DARK_CHART: ChartPalette = {
  teal: "#2DD4BF",
  blue: "#60A5FA",
  success: "#34D399",
  warning: "#FBBF24",
  error: "#F87171",
  grid: "#263548",
  axis: "#94A3B8",
  tooltipBg: "#0F1928",
  tooltipBorder: "#263548",
  tooltipText: "#F1F5F9",
  neutral: "#64748B",
};

const LIGHT_CHART: ChartPalette = {
  teal: "#0D9488",
  blue: "#2563EB",
  success: "#059669",
  warning: "#D97706",
  error: "#DC2626",
  grid: "#E2E8F0",
  axis: "#475569",
  tooltipBg: "#FFFFFF",
  tooltipBorder: "#CBD5E1",
  tooltipText: "#0F172A",
  neutral: "#64748B",
};

const ThemeContext = createContext<ThemeContextValue>({
  theme: "dark",
  toggleTheme: () => {},
  chart: DARK_CHART,
});

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setTheme] = useState<ThemeMode>("dark");

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("streamsight-theme");
      if (saved === "light" || saved === "dark") {
        setTheme(saved);
        return;
      }
      if (window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches) {
        setTheme("light");
      }
    } catch {
      // keep default dark theme
    }
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove("dark", "light");
    root.classList.add(theme);
    try {
      window.localStorage.setItem("streamsight-theme", theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  }, []);

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme,
      toggleTheme,
      chart: theme === "dark" ? DARK_CHART : LIGHT_CHART,
    }),
    [theme, toggleTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext);
}
