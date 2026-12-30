import {
  Code2, FileText, Globe, Image, MessageCircle, Presentation, ScanEye, Sparkles, TextSearch,
} from 'lucide-react'

// Prices mirror the server; they are used only to label saved messages.
export const AGENTS = {
  auto: { label: 'Auto', hint: 'Picks the best specialist', icon: Sparkles },
  chat: { label: 'Chat', hint: 'Talk, write and explain', icon: MessageCircle, cost: 1 },
  search: { label: 'Search', hint: 'Answers with web sources', icon: Globe, cost: 3 },
  coding: { label: 'Code', hint: 'Fix code or build a project', icon: Code2, cost: 5 },
  pdf: { label: 'Report', hint: 'Write a new PDF', icon: FileText, cost: 5 },
  ppt: { label: 'Slides', hint: 'Make a presentation', icon: Presentation, cost: 5 },
  image: { label: 'Image', hint: 'Create a picture', icon: Image, cost: 5 },
  vision: { label: 'Vision', icon: ScanEye, cost: 3 },
  rag: { label: 'Documents', icon: TextSearch, cost: 2 },
}
export const PICKER = ['auto', 'chat', 'search', 'coding', 'pdf', 'ppt', 'image']

export const SUGGESTIONS = [
  { agent: 'chat', text: 'Explain how UPI payments work, step by step' },
  { agent: 'search', text: 'What are the biggest space missions planned for next year?' },
  { agent: 'coding', text: 'Build a pomodoro timer web page with a progress ring' },
  { agent: 'pdf', text: 'Write a short report on rooftop solar for apartment buildings' },
  { agent: 'ppt', text: 'Make slides introducing machine learning to beginners' },
  { agent: 'image', text: 'A quiet hill station at sunrise, watercolour style' },
]
export const ATTACHMENT_TIPS = [
  { icon: TextSearch, text: 'Attach a PDF to ask questions about it, with page links' },
  { icon: ScanEye, text: 'Attach an image to have it explained' },
]
