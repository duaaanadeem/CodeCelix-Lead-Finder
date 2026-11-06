"use client";

import { useMemo, useSyncExternalStore } from "react";
import type { LastSearchRecord } from "@/types/search";

const LAST_JOB_KEY = "leadfinder:lastJob";
const CHANGE_EVENT = "leadfinder:lastJobChange";

function subscribe(onChange: () => void): () => void {
  if (typeof window === "undefined") return () => undefined;
  window.addEventListener("storage", onChange);
  window.addEventListener(CHANGE_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(CHANGE_EVENT, onChange);
  };
}

function getSnapshot(): string | null {
  try {
    return window.localStorage.getItem(LAST_JOB_KEY);
  } catch (error) {
    console.warn("Could not read the last search from local storage:", error);
    return null;
  }
}

function getServerSnapshot(): string | null {
  return null;
}

function notify(): void {
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

export function readLastSearch(): LastSearchRecord | null {
  try {
    const raw = window.localStorage.getItem(LAST_JOB_KEY);
    return raw ? (JSON.parse(raw) as LastSearchRecord) : null;
  } catch (error) {
    console.warn("Could not read the last search from local storage:", error);
    return null;
  }
}

export function saveLastSearch(record: LastSearchRecord): void {
  try {
    window.localStorage.setItem(LAST_JOB_KEY, JSON.stringify(record));
    notify();
  } catch (error) {
    console.warn("Could not save the last search to local storage:", error);
  }
}

export function clearLastSearch(): void {
  try {
    window.localStorage.removeItem(LAST_JOB_KEY);
    notify();
  } catch (error) {
    console.warn("Could not clear the last search from local storage:", error);
  }
}

export function useLastSearch(): LastSearchRecord | null {
  const raw = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);

  return useMemo(() => {
    if (!raw) return null;
    try {
      return JSON.parse(raw) as LastSearchRecord;
    } catch (error) {
      console.warn("Could not parse the last search from local storage:", error);
      return null;
    }
  }, [raw]);
}
