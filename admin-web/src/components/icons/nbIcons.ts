import { defineComponent, h, type Component } from 'vue'

import deleteIcon from '@/assets/nb-icons/delete.png'
import downloadIcon from '@/assets/nb-icons/download.png'
import editPenIcon from '@/assets/nb-icons/edit-pen.png'
import filesIcon from '@/assets/nb-icons/files.png'
import folderOpenedIcon from '@/assets/nb-icons/folder-opened.png'
import lockIcon from '@/assets/nb-icons/lock.png'
import messageIcon from '@/assets/nb-icons/message.png'
import plusIcon from '@/assets/nb-icons/plus.png'
import readingIcon from '@/assets/nb-icons/reading.png'
import refreshIcon from '@/assets/nb-icons/refresh.png'
import searchIcon from '@/assets/nb-icons/search.png'
import uploadIcon from '@/assets/nb-icons/upload.png'

/** Build a lightweight Vue icon component backed by a Nano Banana 3 PNG asset. */
export function createNbIcon(name: string, src: string): Component {
  return defineComponent({
    name: `Nb${name}`,
    setup() {
      return () =>
        h('img', {
          src,
          alt: '',
          class: 'nb-icon-img',
          draggable: false,
          'aria-hidden': 'true',
        })
    },
  })
}

export const Delete = createNbIcon('Delete', deleteIcon)
export const Download = createNbIcon('Download', downloadIcon)
export const EditPen = createNbIcon('EditPen', editPenIcon)
export const Files = createNbIcon('Files', filesIcon)
export const FolderOpened = createNbIcon('FolderOpened', folderOpenedIcon)
export const Lock = createNbIcon('Lock', lockIcon)
export const Message = createNbIcon('Message', messageIcon)
export const Plus = createNbIcon('Plus', plusIcon)
export const Reading = createNbIcon('Reading', readingIcon)
export const Refresh = createNbIcon('Refresh', refreshIcon)
export const Search = createNbIcon('Search', searchIcon)
export const Upload = createNbIcon('Upload', uploadIcon)

export const NB_ICONS: Record<string, Component> = {
  Delete,
  Download,
  EditPen,
  Files,
  FolderOpened,
  Lock,
  Message,
  Plus,
  Reading,
  Refresh,
  Search,
  Upload,
}
