import { defineComponent, h, type Component } from 'vue'

import arrowDownIcon from '@/assets/nb-icons/arrow-down.png'
import chatDotRoundIcon from '@/assets/nb-icons/chat-dot-round.png'
import checkIcon from '@/assets/nb-icons/check.png'
import closeIcon from '@/assets/nb-icons/close.png'
import collectionIcon from '@/assets/nb-icons/collection.png'
import cpuIcon from '@/assets/nb-icons/cpu.png'
import deleteIcon from '@/assets/nb-icons/delete.png'
import documentIcon from '@/assets/nb-icons/document.png'
import downloadIcon from '@/assets/nb-icons/download.png'
import editPenIcon from '@/assets/nb-icons/edit-pen.png'
import expandIcon from '@/assets/nb-icons/expand.png'
import filesIcon from '@/assets/nb-icons/files.png'
import foldIcon from '@/assets/nb-icons/fold.png'
import folderOpenedIcon from '@/assets/nb-icons/folder-opened.png'
import keyIcon from '@/assets/nb-icons/key.png'
import lockIcon from '@/assets/nb-icons/lock.png'
import magicStickIcon from '@/assets/nb-icons/magic-stick.png'
import messageIcon from '@/assets/nb-icons/message.png'
import monitorIcon from '@/assets/nb-icons/monitor.png'
import odometerIcon from '@/assets/nb-icons/odometer.png'
import plusIcon from '@/assets/nb-icons/plus.png'
import postcardIcon from '@/assets/nb-icons/postcard.png'
import readingIcon from '@/assets/nb-icons/reading.png'
import refreshIcon from '@/assets/nb-icons/refresh.png'
import rightIcon from '@/assets/nb-icons/right.png'
import searchIcon from '@/assets/nb-icons/search.png'
import settingIcon from '@/assets/nb-icons/setting.png'
import uploadIcon from '@/assets/nb-icons/upload.png'
import userFilledIcon from '@/assets/nb-icons/user-filled.png'
import userIcon from '@/assets/nb-icons/user.png'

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

export const ArrowDown = createNbIcon('ArrowDown', arrowDownIcon)
export const ChatDotRound = createNbIcon('ChatDotRound', chatDotRoundIcon)
export const Check = createNbIcon('Check', checkIcon)
export const Close = createNbIcon('Close', closeIcon)
export const Collection = createNbIcon('Collection', collectionIcon)
export const Cpu = createNbIcon('Cpu', cpuIcon)
export const Delete = createNbIcon('Delete', deleteIcon)
export const Document = createNbIcon('Document', documentIcon)
export const Download = createNbIcon('Download', downloadIcon)
export const EditPen = createNbIcon('EditPen', editPenIcon)
export const Expand = createNbIcon('Expand', expandIcon)
export const Files = createNbIcon('Files', filesIcon)
export const Fold = createNbIcon('Fold', foldIcon)
export const FolderOpened = createNbIcon('FolderOpened', folderOpenedIcon)
export const Key = createNbIcon('Key', keyIcon)
export const Lock = createNbIcon('Lock', lockIcon)
export const MagicStick = createNbIcon('MagicStick', magicStickIcon)
export const Message = createNbIcon('Message', messageIcon)
export const Monitor = createNbIcon('Monitor', monitorIcon)
export const Odometer = createNbIcon('Odometer', odometerIcon)
export const Plus = createNbIcon('Plus', plusIcon)
export const Postcard = createNbIcon('Postcard', postcardIcon)
export const Reading = createNbIcon('Reading', readingIcon)
export const Refresh = createNbIcon('Refresh', refreshIcon)
export const Right = createNbIcon('Right', rightIcon)
export const Search = createNbIcon('Search', searchIcon)
export const Setting = createNbIcon('Setting', settingIcon)
export const Upload = createNbIcon('Upload', uploadIcon)
export const User = createNbIcon('User', userIcon)
export const UserFilled = createNbIcon('UserFilled', userFilledIcon)

export const NB_ICONS: Record<string, Component> = {
  ArrowDown,
  ChatDotRound,
  Check,
  Close,
  Collection,
  Cpu,
  Delete,
  Document,
  Download,
  EditPen,
  Expand,
  Files,
  Fold,
  FolderOpened,
  Key,
  Lock,
  MagicStick,
  Message,
  Monitor,
  Odometer,
  Plus,
  Postcard,
  Reading,
  Refresh,
  Right,
  Search,
  Setting,
  Upload,
  User,
  UserFilled,
}
