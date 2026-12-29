// The editor ships with the site instead of loading from a public CDN.
import { loader } from '@monaco-editor/react'
import 'monaco-editor/basic-languages/monaco.contribution'
import * as monaco from 'monaco-editor/editor/editor.api'
import EditorWorker from 'monaco-editor/editor/editor.worker?worker'

window.MonacoEnvironment = { getWorker: () => new EditorWorker() }
loader.config({ monaco })
