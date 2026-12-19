import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { Track } from "../types";
import { rememberTrack } from "../preferences";

interface PlayerContextValue {
  currentTrack: Track | null;
  queue: Track[];
  currentIndex: number;
  isPlaying: boolean;
  currentTime: number;
  duration: number;
  volume: number;
  muted: boolean;
  error: string | null;
  externalKey: number;
  playTrack: (track: Track, queue?: Track[]) => void;
  playQueue: (tracks: Track[], startIndex?: number) => void;
  togglePlay: () => void;
  stop: () => void;
  next: () => void;
  previous: () => void;
  seek: (seconds: number) => void;
  setVolumeValue: (value: number) => void;
  toggleMute: () => void;
  dropTrack: (trackId: string) => void;
}

const PlayerContext = createContext<PlayerContextValue | null>(null);

export function PlayerProvider({ children }: { children: ReactNode }) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const loadRequestRef = useRef(0);
  const pendingSeekRef = useRef<number | null>(null);

  const [queue, setQueue] = useState<Track[]>([]);
  const [currentIndex, setCurrentIndex] = useState(-1);
  const queueRef = useRef<Track[]>([]);
  const indexRef = useRef(-1);

  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [volume, setVolume] = useState(0.8);
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [externalKey, setExternalKey] = useState(0);

  useEffect(() => {
    queueRef.current = queue;
  }, [queue]);

  useEffect(() => {
    indexRef.current = currentIndex;
  }, [currentIndex]);

  useEffect(() => {
    const audio = audioRef.current;
    if (audio) {
      audio.volume = volume;
      audio.muted = muted;
    }
  }, [volume, muted]);

  const loadAndPlay = useCallback(async (track: Track) => {
    const audio = audioRef.current;
    const requestId = ++loadRequestRef.current;
    pendingSeekRef.current = null;
    rememberTrack(track.id);

    setError(null);
    setIsPlaying(false);
    setCurrentTime(0);
    setDuration(track.is_external ? 0 : (track.duration ?? 0));
    setExternalKey((key) => key + 1);

    if (!audio) {
      return;
    }

    if (track.is_external || !track.audio_url) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      return;
    }

    audio.src = track.audio_url;
    audio.load();
    try {
      await audio.play();
    } catch (playError) {
      if (
        requestId !== loadRequestRef.current ||
        (playError instanceof DOMException && playError.name === "AbortError")
      ) {
        return;
      }
      setIsPlaying(false);
      setError("Playback could not start. Press Play to try again.");
    }
  }, []);

  const togglePlay = useCallback(() => {
    const track = queueRef.current[indexRef.current];
    const audio = audioRef.current;
    if (!track || !audio || track.is_external || !track.audio_url) {
      return;
    }

    if (audio.paused) {
      setError(null);
      if (!audio.getAttribute("src")) {
        audio.src = track.audio_url;
        audio.load();
      } else if (
        audio.ended ||
        (Number.isFinite(audio.duration) && audio.currentTime >= audio.duration - 0.01)
      ) {
        audio.currentTime = 0;
        setCurrentTime(0);
      }
      const requestId = ++loadRequestRef.current;
      void audio.play().catch((playError) => {
        if (
          requestId !== loadRequestRef.current ||
          (playError instanceof DOMException && playError.name === "AbortError")
        ) {
          return;
        }
        setIsPlaying(false);
        setError("Playback could not start. Press Play to try again.");
      });
    } else {
      audio.pause();
    }
  }, []);

  const playTrack = useCallback(
    (track: Track, sourceQueue: Track[] = []) => {
      let nextQueue = sourceQueue.length > 0 ? sourceQueue : [track];
      let index = nextQueue.findIndex((item) => item.id === track.id);
      if (index === -1) {
        nextQueue = [...nextQueue, track];
        index = nextQueue.length - 1;
      }

      const current = queueRef.current[indexRef.current];
      if (current && current.id === track.id) {
        if (track.is_external) {
          setExternalKey((key) => key + 1);
        } else {
          togglePlay();
        }
        return;
      }

      setQueue(nextQueue);
      setCurrentIndex(index);
      void loadAndPlay(track);
    },
    [loadAndPlay, togglePlay],
  );

  const playQueue = useCallback(
    (tracks: Track[], startIndex = 0) => {
      if (tracks.length === 0) {
        setError("There are no tracks in this queue to play.");
        return;
      }
      const index = Math.min(Math.max(0, startIndex), tracks.length - 1);
      setQueue(tracks);
      setCurrentIndex(index);
      void loadAndPlay(tracks[index]);
    },
    [loadAndPlay],
  );

  const stop = useCallback(() => {
    loadRequestRef.current += 1;
    pendingSeekRef.current = null;
    const audio = audioRef.current;
    const track = queueRef.current[indexRef.current];
    if (audio) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
    }
    setExternalKey((key) => key + 1);
    setIsPlaying(false);
    setCurrentTime(0);
    setError(null);
    setDuration(track && !track.is_external ? (track.duration ?? 0) : 0);
  }, []);

  const next = useCallback(() => {
    const currentQueue = queueRef.current;
    const index = indexRef.current;
    if (index < 0 || index + 1 >= currentQueue.length) {
      return;
    }
    const nextIndex = index + 1;
    setCurrentIndex(nextIndex);
    void loadAndPlay(currentQueue[nextIndex]);
  }, [loadAndPlay]);

  const previous = useCallback(() => {
    const currentQueue = queueRef.current;
    const index = indexRef.current;
    const track = currentQueue[index];
    const audio = audioRef.current;
    if (!track) {
      return;
    }

    if (!track.is_external && audio && audio.getAttribute("src") && audio.currentTime > 3) {
      audio.currentTime = 0;
      setCurrentTime(0);
      return;
    }

    if (index <= 0) {
      if (!track.is_external && audio && audio.getAttribute("src")) {
        audio.currentTime = 0;
        setCurrentTime(0);
      }
      return;
    }

    const previousIndex = index - 1;
    setCurrentIndex(previousIndex);
    void loadAndPlay(currentQueue[previousIndex]);
  }, [loadAndPlay]);

  const handleEnded = useCallback(() => {
    const currentQueue = queueRef.current;
    const index = indexRef.current;
    if (index >= 0 && index + 1 < currentQueue.length) {
      const nextIndex = index + 1;
      setCurrentIndex(nextIndex);
      void loadAndPlay(currentQueue[nextIndex]);
      return;
    }
    // End of the queue: keep the last track selected. Pressing Play restarts it.
    setIsPlaying(false);
  }, [loadAndPlay]);

  const seek = useCallback((seconds: number) => {
    const track = queueRef.current[indexRef.current];
    const audio = audioRef.current;
    if (!track || track.is_external || !audio) {
      return;
    }
    const max =
      Number.isFinite(audio.duration) && audio.duration > 0
        ? audio.duration
        : (track.duration ?? 0);
    const target = max > 0 ? Math.min(Math.max(seconds, 0), max) : 0;
    if (audio.getAttribute("src")) {
      try {
        audio.currentTime = target;
      } catch {
        // Some browsers need metadata before seeking. The range still moves.
      }
    } else {
      pendingSeekRef.current = target;
    }
    setCurrentTime(target);
  }, []);

  const setVolumeValue = useCallback((value: number) => {
    const clamped = Math.min(1, Math.max(0, value));
    setVolume(clamped);
    if (clamped > 0) {
      setMuted(false);
    }
  }, []);

  const toggleMute = useCallback(() => {
    const effectivelyMuted = muted || volume === 0;
    if (effectivelyMuted) {
      setMuted(false);
      if (volume === 0) {
        setVolume(0.5);
      }
    } else {
      setMuted(true);
    }
  }, [muted, volume]);

  const dropTrack = useCallback((trackId: string) => {
    const currentQueue = queueRef.current;
    const oldIndex = indexRef.current;
    const removingIndex = currentQueue.findIndex((item) => item.id === trackId);
    if (removingIndex === -1) {
      return;
    }
    const newQueue = currentQueue.filter((item) => item.id !== trackId);
    queueRef.current = newQueue;

    if (removingIndex === oldIndex) {
      loadRequestRef.current += 1;
      pendingSeekRef.current = null;
      const audio = audioRef.current;
      if (audio) {
        audio.pause();
        audio.removeAttribute("src");
        audio.load();
      }
      indexRef.current = -1;
      setQueue(newQueue);
      setCurrentIndex(-1);
      setIsPlaying(false);
      setCurrentTime(0);
      setDuration(0);
      setExternalKey((key) => key + 1);
      setError(null);
      return;
    }

    const newIndex = removingIndex < oldIndex ? oldIndex - 1 : oldIndex;
    indexRef.current = newIndex;
    setQueue(newQueue);
    setCurrentIndex(newIndex);
  }, []);

  // Audio element events.
  const handleLoadedMetadata = () => {
    const audio = audioRef.current;
    if (!audio || !audio.getAttribute("src")) {
      return;
    }
    if (Number.isFinite(audio.duration)) {
      setDuration(audio.duration);
    }
    if (pendingSeekRef.current !== null) {
      const target = Math.min(
        pendingSeekRef.current,
        Number.isFinite(audio.duration) ? audio.duration : pendingSeekRef.current,
      );
      pendingSeekRef.current = null;
      try {
        audio.currentTime = target;
        setCurrentTime(target);
      } catch {
        // Ignore seek errors; playback still starts from the beginning.
      }
    }
  };

  const handleDurationChange = () => {
    const audio = audioRef.current;
    if (!audio || !audio.getAttribute("src")) {
      return;
    }
    if (Number.isFinite(audio.duration) && audio.duration > 0) {
      setDuration(audio.duration);
    }
  };

  const handleTimeUpdate = () => {
    const audio = audioRef.current;
    if (audio && audio.getAttribute("src")) {
      setCurrentTime(audio.currentTime);
    }
  };

  const handleAudioError = () => {
    const audio = audioRef.current;
    if (!audio || !audio.getAttribute("src")) {
      return;
    }
    setIsPlaying(false);
    setError(
      "This track could not be played. The file may be missing, or the browser cannot decode it.",
    );
  };

  const currentTrack = currentIndex >= 0 ? (queue[currentIndex] ?? null) : null;

  const value = useMemo<PlayerContextValue>(
    () => ({
      currentTrack,
      queue,
      currentIndex,
      isPlaying,
      currentTime,
      duration,
      volume,
      muted,
      error,
      externalKey,
      playTrack,
      playQueue,
      togglePlay,
      stop,
      next,
      previous,
      seek,
      setVolumeValue,
      toggleMute,
      dropTrack,
    }),
    [
      currentTrack,
      queue,
      currentIndex,
      isPlaying,
      currentTime,
      duration,
      volume,
      muted,
      error,
      externalKey,
      playTrack,
      playQueue,
      togglePlay,
      stop,
      next,
      previous,
      seek,
      setVolumeValue,
      toggleMute,
      dropTrack,
    ],
  );

  return (
    <PlayerContext.Provider value={value}>
      {children}
      <audio
        ref={audioRef}
        preload="metadata"
        onLoadedMetadata={handleLoadedMetadata}
        onDurationChange={handleDurationChange}
        onTimeUpdate={handleTimeUpdate}
        onEnded={handleEnded}
        onPlay={() => {
          setIsPlaying(true);
          setError(null);
        }}
        onPause={() => setIsPlaying(false)}
        onError={handleAudioError}
      />
    </PlayerContext.Provider>
  );
}

export function usePlayer(): PlayerContextValue {
  const context = useContext(PlayerContext);
  if (!context) {
    throw new Error("usePlayer must be used inside a PlayerProvider.");
  }
  return context;
}
