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
        type: 'toggle',
        messageKey: 'WristFlick',
        label: 'Wrist flick = next page',
        description: 'Flick or tap your wrist to turn to the next page (uses a little more battery).',
        defaultValue: false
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
