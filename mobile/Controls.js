import React from 'react';
import {Pressable, StyleSheet, Text, TextInput, View} from 'react-native';
import feather from 'react-native-vector-icons/glyphmaps/Feather.json';
import material from 'react-native-vector-icons/glyphmaps/MaterialCommunityIcons.json';

export const green = '#126149', ink = '#143E33', muted = '#526D62', gold = '#FFD47A';

export function Icon({name, size = 20, color = green, style}) {
  const line = feather[name];
  const fontFamily = line ? 'Feather' : 'MaterialCommunityIcons';
  return <Text accessible={false} allowFontScaling={false}
    style={[{fontFamily, fontSize:size, color, includeFontPadding:false}, style]}>
    {String.fromCodePoint(line || material[name])}
  </Text>;
}

export function Button({icon, title, onPress, secondary, disabled, style}) {
  const color = secondary ? green : 'white';
  return <Pressable accessibilityRole="button" accessibilityState={{disabled:!!disabled}}
    onPress={onPress} disabled={disabled} style={({pressed}) => [
      s.button, secondary && s.secondary, style, disabled && {opacity:0.46}, pressed && {opacity:0.72},
    ]}>
    {icon && <Icon name={icon} size={19} color={color} />}
    <Text style={{fontSize:16, fontWeight:'700', textAlign:'center', flexShrink:1, color}}>{title}</Text>
  </Pressable>;
}

export function Input({label, value, onChangeText, unit, half, ...props}) {
  return <View style={[{gap:7}, half && {flexGrow:1, flexBasis:116}]}>
    <Text style={s.label}>{label}</Text>
    <View style={s.inputBox}>
      <TextInput accessibilityLabel={label} placeholderTextColor="#778B82"
        selectionColor={green} maxLength={unit ? 7 : 80}
        keyboardType={unit ? 'decimal-pad' : 'default'} autoCorrect={false}
        value={value} onChangeText={onChangeText} style={s.input} {...props}/>
      {unit && <Text style={s.hint}>{unit}</Text>}
    </View>
  </View>;
}

// Paisaje construido con formas y glifos locales. No requiere conexión ni imágenes remotas.
export function Pasture() {
  return <View accessible={false} importantForAccessibility="no-hide-descendants" style={s.land}>
    <View style={s.sun}/>
    <View style={[s.hill, {right:'-22%', bottom:-100, backgroundColor:'#A2C698'}]}/>
    <View style={[s.hill, {left:'-30%', bottom:-111, backgroundColor:'#72AC83'}]}/>
    <Icon name="barn" size={57} color="#285E4B" style={{position:'absolute', left:'14%', bottom:53}}/>
    <Icon name="pine-tree" size={41} color="#285E4B" style={{position:'absolute', left:'5%', bottom:54}}/>
    <View style={[s.hill, {left:'-10%', bottom:-132, backgroundColor:'#31795D'}]}/>
    <View style={[s.hill, {right:'-30%', bottom:-129, backgroundColor:'#154E3D'}]}/>
    <Icon name="cow" size={67} color="#FFFAE6" style={{position:'absolute', bottom:20, right:'24%'}}/>
    <Icon name="cow" size={40} color={gold} style={{position:'absolute', bottom:20, right:'13%', transform:[{scaleX:-1}]}}/>
    {[0,1,2,3].map(i => <View key={i} style={{position:'absolute', width:5,height:33,backgroundColor:ink,left:12+i*28,bottom:1,borderRadius:2}}/>)}
    {[9,22].map(bottom => <View key={bottom} style={{position:'absolute',width:110,height:4,bottom,backgroundColor:ink}}/>)}
  </View>;
}

export const s = StyleSheet.create({
  root:{flex:1, backgroundColor:'#F6F7F1'},
  body:{flexGrow:1, paddingHorizontal:20, paddingVertical:18, gap:18, width:'100%', maxWidth:650, alignSelf:'center'},
  row:{flexDirection:'row', alignItems:'center', gap:10},
  spread:{flexDirection:'row', alignItems:'center', justifyContent:'space-between', gap:10},
  card:{backgroundColor:'white', borderWidth:1, borderColor:'#DFE6DD', borderRadius:20, padding:17, gap:14},
  heading:{fontSize:28, fontWeight:'800', letterSpacing:-0.85, color:ink},
  sub:{fontSize:18, fontWeight:'700', letterSpacing:-0.3, color:ink},
  label:{fontSize:14, fontWeight:'600', color:ink},
  hint:{fontSize:14, color:muted, lineHeight:20},
  tiny:{fontSize:11, fontWeight:'700', color:green, letterSpacing:1.3},
  button:{minHeight:52, paddingVertical:10, paddingHorizontal:15, justifyContent:'center', flexDirection:'row',
    alignItems:'center', gap:9, borderRadius:14, backgroundColor:green},
  secondary:{backgroundColor:'#E8F2EA'},
  inputBox:{flexDirection:'row',alignItems:'center',borderWidth:1,borderColor:'#CAD7CF',borderRadius:12,
    paddingHorizontal:13,backgroundColor:'#FAFCF9'},
  input:{flex:1, color:ink, minHeight:50, fontSize:16, paddingHorizontal:0, paddingVertical:8},
  land:{height:162, borderRadius:22, overflow:'hidden', backgroundColor:'#D6EBD6'},
  sun:{position:'absolute',width:67,height:67,right:'14%',top:16,borderRadius:34,backgroundColor:'#FFCF6C'},
  hill:{position:'absolute', width:'115%', height:180, borderRadius:500, transform:[{scaleX:1.17}]},
  sheet:{backgroundColor:'white',borderTopLeftRadius:24,borderTopRightRadius:24,padding:22,gap:18,maxHeight:'90%'},
  shade:{flex:1,backgroundColor:'#0A271FA8',justifyContent:'flex-end'},
  tab:{flex:1, alignItems:'center', justifyContent:'center', paddingVertical:8, gap:4, borderRadius:15},
  touch:{minHeight:45, minWidth:44, justifyContent:'center', alignItems:'center'},
  banner:{backgroundColor:ink, padding:20, gap:12,borderRadius:20},
});
