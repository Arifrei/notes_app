/**
 * Tiptap Initialization Module
 * Imports Tiptap from CDN and exposes it globally for use by editor.js
 */

import { Editor } from 'https://esm.sh/@tiptap/core@2.1.13';
import StarterKit from 'https://esm.sh/@tiptap/starter-kit@2.1.13';

// Expose Tiptap to global scope so editor.js can use it
window.TiptapEditor = Editor;
window.TiptapStarterKit = StarterKit;

console.log('Tiptap initialized and exposed globally');
