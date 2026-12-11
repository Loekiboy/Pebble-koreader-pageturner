/* Clay configuration page. messageKey names must exist in package.json "messageKeys". */
module.exports = [
  {
    type: 'heading',
    defaultValue: 'KOReader Page Turner'
  },
  {
    type: 'text',
    defaultValue: 'Turn the pages of your KOReader book on your e-reader with your Pebble buttons.'
  },
  {
    type: 'section',
    items: [
      {
        type: 'heading',
        defaultValue: 'E-reader'
      },
      {
        type: 'input',
        messageKey: 'ReaderIP',
        label: 'E-reader IP address',
        description: 'Find the IP address in KOReader → Settings → Network → Pebble page turner',
        defaultValue: '',
        attributes: {
          type: 'text',
          placeholder: 'e.g. 192.168.1.42',
          autocapitalize: 'off',
          autocorrect: 'off'
        }
      },
      {
        type: 'input',
        messageKey: 'ReaderPort',
        label: 'Port',
        description: 'Default 8765',
        defaultValue: '8765',
        attributes: {
          type: 'number',
          min: 1,
          max: 65535
        }
      },
      {
        type: 'text',
        defaultValue: 'Phone and e-reader must be on the same Wi-Fi network.'
      }
    ]
  },
  {
    type: 'section',
    items: [
      {
        type: 'heading',
        defaultValue: 'Watch'
      },
      {
        type: 'toggle',
        messageKey: 'VibrateOnSuccess',
        label: 'Short vibration on each successful action',
        defaultValue: false
      },
      {
        type: 'select',
        messageKey: 'GestureMode',
        label: 'Gesture = next page',
        description: 'Wrist turn: quickly rotate your forearm about 90° (like turning a key) and back. Shake: shake your wrist. Uses a little more battery.',
        defaultValue: '0',
        options: [
          { label: 'Off', value: '0' },
          { label: 'Wrist turn (flick)', value: '1' },
          { label: 'Shake', value: '2' }
        ]
      },
      {
        type: 'slider',
        messageKey: 'TurnSensitivity',
        label: 'Wrist turn sensitivity',
        description: '1 = about 70° turn needed, 5 = about 30° is enough. Only used with Wrist turn.',
        defaultValue: 4,
        min: 1,
        max: 5,
        step: 1
      },
      {
        type: 'slider',
        messageKey: 'ShakeSensitivity',
        label: 'Shake sensitivity',
        description: '1 = needs a hard shake, 5 = a light shake is enough. Only used with Shake.',
        defaultValue: 3,
        min: 1,
        max: 5,
        step: 1
      },
      {
        type: 'toggle',
        messageKey: 'SwapButtons',
        label: 'Swap buttons (UP = next)',
        defaultValue: false
      }
    ]
  },
  {
    type: 'submit',
    defaultValue: 'Save'
  }
];
