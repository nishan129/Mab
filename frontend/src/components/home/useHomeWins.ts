import { useEffect, useState } from 'react';
import { api } from '../../services/api';
import { resolveApiUrl } from '../../services/endpointConfig';
import { newestFirst, WIN_LIMIT, type LiveWin } from './homeWins';

export function useHomeWins() {
  const [wins, setWins] = useState<LiveWin[]>([]);
  useEffect(() => {
    let active = true;
    let receivedSnapshot = false;
    void api.get<{ wins: LiveWin[] }>('/api/live-wins?limit=' + WIN_LIMIT)
      .then(data => {
        if (active && !receivedSnapshot && Array.isArray(data?.wins)) setWins(newestFirst(data.wins));
      }).catch(() => undefined);

    const stream = new EventSource(resolveApiUrl('/api/live-wins/stream?limit=' + WIN_LIMIT));
    const onWins = (event: Event) => {
      try {
        const payload = JSON.parse((event as MessageEvent).data);
        if (active && Array.isArray(payload?.wins)) {
          receivedSnapshot = true;
          setWins(newestFirst(payload.wins));
        }
      } catch { /* Wait for the next valid snapshot. */ }
    };
    stream.addEventListener('live-wins', onWins);
    return () => {
      active = false;
      stream.removeEventListener('live-wins', onWins);
      stream.close();
    };
  }, []);
  return wins;
}
