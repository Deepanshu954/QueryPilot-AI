/**
 * The files a visitor has added stay in their browser. A server only keeps them for a while, and when it has
 * lost one, the page sends it again.
 */
export interface FileKeeper {
  put(mark: string, file: File): Promise<void>;
  get(mark: string): Promise<File | undefined>;
  drop(mark: string): Promise<void>;
}

export class MemoryFiles implements FileKeeper {
  private readonly files = new Map<string, File>();

  async put(mark: string, file: File) {
    this.files.set(mark, file);
  }
  async get(mark: string) {
    return this.files.get(mark);
  }
  async drop(mark: string) {
    this.files.delete(mark);
  }
}

/** Uses the browser's own database, so the files are still there after a reload. */
export class BrowserFiles implements FileKeeper {
  private static readonly STORE = 'files';
  private readonly reserve = new MemoryFiles(); // a private window may refuse the real thing

  private async run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
    const database = await new Promise<IDBDatabase>((resolve, reject) => {
      const opening = indexedDB.open('querypilot', 1);
      opening.onupgradeneeded = () => opening.result.createObjectStore(BrowserFiles.STORE);
      opening.onsuccess = () => resolve(opening.result);
      opening.onerror = () => reject(opening.error);
    });
    try {
      return await new Promise<T>((resolve, reject) => {
        const request = work(database.transaction(BrowserFiles.STORE, mode).objectStore(BrowserFiles.STORE));
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    } finally {
      database.close();
    }
  }

  async put(mark: string, file: File) {
    await this.reserve.put(mark, file);
    await this.run('readwrite', (store) => store.put(file, mark)).catch(() => {});
  }
  async get(mark: string) {
    return (await this.reserve.get(mark)) ?? (await this.run<File | undefined>('readonly', (store) => store.get(mark)).catch(() => undefined));
  }
  async drop(mark: string) {
    await this.reserve.drop(mark);
    await this.run('readwrite', (store) => store.delete(mark)).catch(() => {});
  }
}
