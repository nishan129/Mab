import { useCallback, useEffect, useState } from 'react';
import { gameService } from '../../services/gameService';
import type { GameItem } from '../../types';

export function useLobby() {
  const [games, setGames] = useState<GameItem[]>([]);
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');
  const [request, setRequest] = useState(0);
  const retry = useCallback(() => {
    setState('loading');
    setRequest(value => value + 1);
  }, []);

  useEffect(() => {
    let active = true;
    gameService.getGameList().then(result => {
      if (!active) return;
      if (!Array.isArray(result?.games)) throw new Error('Invalid catalog');
      setGames(result.games);
      setState('ready');
    }).catch(() => {
      if (!active) return;
      setGames([]);
      setState('error');
    });
    return () => { active = false; };
  }, [request]);

  return { games, loading: state === 'loading', failed: state === 'error', retry };
}
