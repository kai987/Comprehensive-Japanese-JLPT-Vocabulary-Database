import React from 'react';
import {createRoot} from 'react-dom/client';
import {UiProvider} from './ui-language.tsx';
import App from './App.tsx';
import {recoverPreferences} from './progress-settings.ts';
void recoverPreferences().then(()=>createRoot(document.getElementById('root')!).render(<React.StrictMode><UiProvider><App/></UiProvider></React.StrictMode>));
