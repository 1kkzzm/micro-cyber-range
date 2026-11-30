interface Display {
  getElement(): HTMLElement;
  getWidth(): number;
  scale(factor: number): void;
  showCursor(show: boolean): void;
  onresize: (() => void) | null;
}

interface Tunnel {
  onerror: (() => void) | null;
  onstatechange: ((state: number) => void) | null;
}

interface MouseState {
  x: number;
  y: number;
  left: boolean;
  middle: boolean;
  right: boolean;
  up: boolean;
  down: boolean;
}

interface GuacamoleLibrary {
  Client: {
    new (tunnel: Tunnel): {
      connect(data: string): void;
      disconnect(): void;
      getDisplay(): Display;
      sendSize(width: number, height: number): void;
      sendKeyEvent(pressed: number, keysym: number): void;
      sendMouseState(state: MouseState, applyDisplayScale: boolean): void;
      onerror: (() => void) | null;
      onstatechange: ((state: number) => void) | null;
    };
    State: { CONNECTED: number; DISCONNECTED: number };
  };
  Tunnel: { State: { CLOSED: number } };
  WebSocketTunnel: new (path: string) => Tunnel;
  Keyboard: new (element: HTMLElement) => {
    reset(): void;
    onkeydown: ((keysym: number) => boolean) | null;
    onkeyup: ((keysym: number) => void) | null;
  };
  Mouse: new (element: HTMLElement) => {
    onEach(names: string[], callback: (event: { state: MouseState }) => void): void;
    on(name: string, callback: () => void): void;
  };
}

let loading: Promise<GuacamoleLibrary> | undefined;

export function loadGuacamole(): Promise<GuacamoleLibrary> {
  if (loading) return loading;
  loading = new Promise<GuacamoleLibrary>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "/vendor/guacamole-1.6.0/all.min.js";
    const unavailable = () => {
      script.remove();
      reject(new Error("Could not load the Guacamole library"));
    };
    script.onload = () => {
      const guacamole = (window as Window & { Guacamole?: GuacamoleLibrary }).Guacamole;
      if (guacamole) resolve(guacamole);
      else unavailable();
    };
    script.onerror = unavailable;
    document.head.appendChild(script);
  }).catch((error: unknown) => {
    loading = undefined;
    throw error;
  });
  return loading;
}
