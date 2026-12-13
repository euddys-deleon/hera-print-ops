"use client";

import { useState } from "react";

/* Campo de contraseña con botón para mostrarla u ocultarla. */
export default function PasswordInput({ className = "", ...props }: React.InputHTMLAttributes<HTMLInputElement>) {
  const [shown, setShown] = useState(false);
  return (
    <span className="relative mt-1 block">
      <input {...props} type={shown ? "text" : "password"} className={`${className} !mt-0 pr-11`} />
      <button type="button" onClick={() => setShown((v) => !v)}
        aria-label={shown ? "Ocultar contraseña" : "Mostrar contraseña"} aria-pressed={shown}
        className="eye-toggle absolute inset-y-0 right-0 grid w-11 place-items-center text-plum-400 hover:text-accent">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
          <circle cx="12" cy="12" r="3" />
          {!shown && <path d="M4 4l16 16" className="eye-slash" />}
        </svg>
      </button>
    </span>
  );
}
