import { useCallback, useEffect, useState } from 'react';
import type { Api } from '../../api/api';
import type { Overview, Session } from '../../api/types';

const NOTHING: Overview = { databases: [], ideas: [], kinds: [], notice: null };

/** Who is asking, and what there is to ask. */
export function useWorkspace(api: Api) {
  const [session, setSession] = useState<Session | null>(null);
  const [overview, setOverview] = useState(NOTHING);
  const [failure, setFailure] = useState<string | null>(null);

  // The session comes first: it brings the cookie that all other requests need.
  const load = useCallback(async () => {
    try {
      const who = await api.session();
      setOverview(who.access === 'locked' ? NOTHING : await api.overview());
      setSession(who);
      setFailure(null);
    } catch (error) {
      setFailure((error as Error).message);
    }
  }, [api]);

  useEffect(() => {
    void Promise.resolve().then(load);
  }, [load]);

  /** Does something on the server, then looks again. */
  const act = async (work: () => Promise<unknown>) => {
    try {
      await work();
      await load();
    } catch (error) {
      setFailure((error as Error).message);
    }
  };
  return { session, overview, failure, load, act };
}
