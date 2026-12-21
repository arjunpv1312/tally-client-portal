/**
 * Tenant-partitioned local cache for read-through dashboard snapshots.
 * IndexedDB persists company-keyed records; memory keeps SSR and restricted
 * browser contexts usable. Call clearLocalVault on sign-out.
 */
export type VaultSnapshot<T = unknown> = {
  vouchers: T[];
  gst_vouchers?: T[];
  financial_summaries: T[];
  sync_runs: T[];
  lastDeltaCursor: string | null;
};

const DB_NAME = "tally-sync-local-vault";
const STORE_NAME = "company-vault";
const memory = new Map<string, VaultSnapshot>();

function isBrowser(): boolean {
  return typeof window !== "undefined" && typeof indexedDB !== "undefined";
}

function openDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => {
      if (!request.result.objectStoreNames.contains(STORE_NAME)) {
        request.result.createObjectStore(STORE_NAME);
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("IndexedDB unavailable"));
  });
}

async function readRecord(companyId: string): Promise<VaultSnapshot | null> {
  if (!isBrowser()) return memory.get(companyId) ?? null;
  try {
    const db = await openDatabase();
    return await new Promise((resolve, reject) => {
      const transaction = db.transaction(STORE_NAME, "readonly");
      const request = transaction.objectStore(STORE_NAME).get(companyId);
      request.onsuccess = () => resolve((request.result as VaultSnapshot) ?? null);
      request.onerror = () => reject(request.error ?? new Error("Vault read failed"));
    });
  } catch {
    return memory.get(companyId) ?? null;
  }
}

async function writeRecord(companyId: string, snapshot: VaultSnapshot): Promise<void> {
  memory.set(companyId, snapshot);
  if (!isBrowser()) return;
  try {
    const db = await openDatabase();
    await new Promise<void>((resolve, reject) => {
      const transaction = db.transaction(STORE_NAME, "readwrite");
      transaction.objectStore(STORE_NAME).put(snapshot, companyId);
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error ?? new Error("Vault write failed"));
    });
  } catch {
    // Memory fallback remains available for private browsing.
  }
}

export async function readLocalVault<T = unknown>(
  companyId: string,
): Promise<VaultSnapshot<T> | null> {
  return (await readRecord(companyId)) as VaultSnapshot<T> | null;
}

export async function writeLocalVault<T = unknown>(
  companyId: string,
  snapshot: VaultSnapshot<T>,
): Promise<void> {
  await writeRecord(companyId, snapshot as VaultSnapshot);
}

export async function mergeLocalVault<T extends { id?: string }>(
  companyId: string,
  collection: "vouchers" | "gst_vouchers" | "financial_summaries" | "sync_runs",
  rows: T[],
  lastDeltaCursor: string | null = null,
): Promise<VaultSnapshot<T>> {
  const existing = (await readLocalVault<T>(companyId)) ?? {
    vouchers: [],
    gst_vouchers: [],
    financial_summaries: [],
    sync_runs: [],
    lastDeltaCursor: null,
  };
  const byId = new Map<string, T>();
  for (const row of (existing[collection] as T[] | undefined) ?? []) {
    if (row.id) byId.set(row.id, row);
  }
  for (const row of rows) {
    if (!row.id) continue;
    const previous = byId.get(row.id);
    byId.set(row.id, previous ? { ...previous, ...row } : row);
  }
  const merged = {
    ...existing,
    [collection]: [...byId.values()],
    lastDeltaCursor: lastDeltaCursor ?? existing.lastDeltaCursor,
  } as VaultSnapshot<T>;
  await writeLocalVault(companyId, merged);
  return merged;
}

export async function clearLocalVault(companyId?: string): Promise<void> {
  if (companyId) {
    memory.delete(companyId);
  } else {
    memory.clear();
  }
  if (!isBrowser()) return;
  try {
    const db = await openDatabase();
    await new Promise<void>((resolve, reject) => {
      const transaction = db.transaction(STORE_NAME, "readwrite");
      const store = transaction.objectStore(STORE_NAME);
      if (companyId) store.delete(companyId);
      else store.clear();
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error ?? new Error("Vault clear failed"));
    });
  } catch {
    // Complete local cleanup remains represented by the in-memory purge.
  }
}
