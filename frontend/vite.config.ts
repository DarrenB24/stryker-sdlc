import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
const webPort=Number(process.env.SDLC_WEB_PORT||5173);
const apiPort=Number(process.env.SDLC_API_PORT||8000);
export default defineConfig({root:'frontend', plugins:[react()], server:{host:'127.0.0.1',port:webPort,strictPort:true,headers:{'Cache-Control':'no-store, no-cache, must-revalidate','Pragma':'no-cache','Expires':'0'},proxy:{'/api':`http://127.0.0.1:${apiPort}`}},build:{outDir:'dist',chunkSizeWarningLimit:1600,rollupOptions:{input:{main:'frontend/index.html',classic:'frontend/classic.html'}}}});
