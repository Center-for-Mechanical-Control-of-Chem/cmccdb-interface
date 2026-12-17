<!--
 Copyright 2023 Open Reaction Database Project Authors

 Licensed under the Apache License, Version 2.0 (the "License");
 you may not use this file except in compliance with the License.
 You may obtain a copy of the License at

     http://www.apache.org/licenses/LICENSE-2.0

 Unless required by applicable law or agreed to in writing, software
 distributed under the License is distributed on an "AS IS" BASIS,
 WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 See the License for the specific language governing permissions and
 limitations under the License.
-->

<script>
import ModalKetcher from '@/components/ModalKetcher'
// import jspb from "google-protobuf"
import reaction_pb, { reaction_json } from "cmccdb-schema"
import AdvancedSearchInput from './AdvancedSearchInput'

export default {
  components: {
    AdvancedSearchInput
  },
  props: { showSubmit: {type: Boolean, default: true} },
  emits: ["updateSearch"],
  data() {
    return {
        messageObj: null,
        rootObj: reaction_pb,
        protoTree: {},
        protoSubtrees: {},
        displayedOptions: {},
        displayedFields: {},
        displayedKeys: null,
        queryData: {},
        queryDisplay: "",
        fieldMaps: {},
        loadError: ""
    }
  },
  // mounted() {
  // }
  // computed: {
  //   defaultQuery() {
  //     return this.$route.query
  //   }
  // },
  methods: {

    parseMessageFieldMap(root) {
      if (typeof root.deserializeBinaryFromReader !== "undefined") {
        const deserializerBody = root.deserializeBinaryFromReader.toString();
        const re = /case (\d+):\s*var\s*value\s*=\s*([^;]+)/g;
        let res = deserializerBody.match(re);
        if (res !== null) {
          let typeMap = {}
          res.map((td) => {
            let r2 = td.match(/case (\d+):\s*var\s*value\s*=\s*([^;]+)/);
            const num = parseInt(r2[1]);
            const tc = r2[2];
            typeMap[num] = this.parseTypeField(tc);
          })
          return typeMap;
        } else {
          return null;
        }
      }
    },

    parseTypeField(tc) {
      let res = tc.match(/new\s*proto\.cmccdb\.([^()]+)/);
      if (res !== null) {
        return res[1];
      } else {
        // console.log(tc);
        res = tc.match(/reader.read(\w+)/);
        if (res !== null) {
          return res[1].toLowerCase();
        } else {
          res = tc.match(/msg.get(\w+)/);
          if (res !== null) {
            return res[1];
          } else {
            return tc
          }
        }
      }

    },

    reflectReturnType(baseMap, root, field, allowImplicit=false) {
      // TODO: make this less of a hack

      const getter = root[field];
      let retStr = getter.toString();
      // console.log(retStr);
      if (allowImplicit) {
        const re = /proto\.cmccdb\.[\w.]+/;
        let res = retStr.match(re);
        if (res !== null) {
          res = res[0].split(".");
          res = res.slice(2, res.length);
          retStr = res.join(".");
        } else {
          const tre = /type {.+?}/;
          res = retStr.match(tre);
          if (res !== null) {
            retStr = res[0].split("{")[1].slice(0, -1);
          }
        }
      } else {
        const re = /jspb.Message.get\w+\(([^()]+)\)/;
        let res = retStr.match(re);
        if (res !== null) {
          let rmatch = res[1].match(/\d+/);
          let num = parseInt(rmatch[0]);
          retStr = baseMap[num]
        }
      }
      return retStr;
    },

    loadBaseFields(key) {
      // console.log(reaction_pb["reaction_json"]);
      if (typeof this.fieldMaps[key] === "undefined") {
        this.fieldMaps[key] = this.parseMessageFieldMap(reaction_pb[key]);
      }
      return this.fieldMaps[key];
    },

    reflectFieldNames(typeDat, baseMsg, key) {
      let fieldTypes = {};
      const root = baseMsg[key];
      if (typeof root["allowedValues"] === "object" && root["allowedValues"] !== null) {
        fieldTypes = root;
      } else {
          const bm = this.loadBaseFields(key);
          Object.keys(Object.getPrototypeOf(root)).map( (field) => {
            if (field.startsWith('get')) {
              fieldTypes[field.slice(3, field.length+1)] = this.reflectReturnType(bm, root, field);
            }
          })
      }

      return fieldTypes;

    },

    loadSubtypes(rootType, basePath) {
      Object.entries(rootType).map(([subfield, value]) => {
        const key = basePath+"."+subfield;
        if (value !== null && typeof value === "object" && !Array.isArray(value)) {
          this.messageObj[key] = {"allowedValues":value};
        } else if (Object.keys(value).includes("toObject")) {
          let val = new value;
          this.messageObj[key] = val;
          this.loadSubtypes(value, key);
        }
      })
    },

    loadBaseMessage() {
      if (this.messageObj === null) {
        this.messageObj = {};
        Object.keys(reaction_pb).map((field) => {
          this.messageObj[field] = new reaction_pb[field];
          // console.log(field, Object.entries(reaction_pb[field]));
          this.loadSubtypes(reaction_pb[field], field)
        })
      }
      
      return this.messageObj;
    },

    loadProtoSubTypes(key) {
      if (typeof this.protoTree[key] === "undefined") {
        const bm = this.loadBaseMessage();
        // console.log(key, bm[key]);
        if (typeof bm[key] !== "undefined") {
          this.protoTree[key] = this.reflectFieldNames(reaction_pb, bm, key);
        } else {
          this.protoTree[key] = null;
        }
      }

      return this.protoTree[key];
    },

    getPrimaryTree() {
      const schema = reaction_json || reaction_pb["reaction_json"];
      if (!schema) throw new Error("Search fields could not be loaded. Please refresh the page or contact the database maintainer.");
      return schema;
      // return this.buildSubTree("Reaction", 1)
    },

    getKeys() {
        return Object.keys(this.getPrimaryTree()).concat(["DatasetID"])
    },

    getTypes() {
        return this.loadProtoSubTypes("Reaction");
    },

    getField(f) {
        return this.getPrimaryTree()[f];
    },

    resolveType(val, recursionDepth=-1) {
      const base = val;
      let rv = val;
      if (typeof val === "string") {
          if (val === "string") {
            rv = val
          } else if (["int32"].includes(val)){
            rv = val
          } else if (val.startsWith("!")) {
            const re = /Array<.*>/;
            let res = val.match(re);
            if (res !== null) {
              rv = res[0].split("<", 2)[1].slice(0, -1);
            } else {
              rv = val;
            }
          } else if (recursionDepth != 0) {
            //TODO: map strings to enums
            // res[subkey] = null;
            rv = this.buildSubTree(val, recursionDepth-1);
          }
      }
      return rv;
    },

    buildSubTree(key, recursionDepth=-1) {
      return reaction_pb.reaction_json[key];
      // if (typeof this.protoSubtrees[key] === "undefined" || this.protoSubtrees[key] === null) {
      //   if (this.loadProtoSubTypes(key) !== null) {
      //     let baseTypes = this.loadProtoSubTypes(key);
      //     let res = {};
      //     for (const subkey of Object.keys(baseTypes)) {
      //       res[subkey] = this.resolveType(baseTypes[subkey], recursionDepth)
      //     }
      //     this.protoSubtrees[key] = res;
      //   } else {
      //     this.protoSubtrees[key] = "Concrete Type:" + key;
      //   }
      // } else {
      //   let baseTypes = this.loadProtoSubTypes(key);
      //   if (baseTypes !== null) {
      //     this.protoSubtrees[key] = {};
      //     for (const subkey of Object.keys(baseTypes)) {
      //       if (typeof this.protoSubtrees[key][subkey] === "undefined") {
      //         this.protoSubtrees[key][subkey] = this.resolveType(baseTypes[subkey], recursionDepth)
      //       }
      //     }
      //   }
      // }

      // return this.protoSubtrees[key];

    },

    _setupDataTree(types) {
      let data = {};
      for (const [field, _] of Object.entries(types)) {
        this._setupField(types, data, field)
      }
      return data
    },
    addListField(keySpec) {
      let baseFields = this.displayedFields;
      let data = this.queryData;
      for (const k of keySpec) {
        if (typeof k === "string") {
          baseFields = baseFields[k];
        }
        data = data[k];
      }
      
      let subdata = typeof baseFields === "string" ? "" : this._setupDataTree(baseFields);
      data.push(subdata)
    },
    handleAddField(message) {
      this.addListField(message["path"])
    },

    dropListField(keySpec) {
      // let baseFields = this.displayedFields;
      let data = this.queryData;
      for (const k of keySpec) {
        // baseFields = baseFields[k];
        data = data[k];
      }

      data.pop()
    },
    handleRemoveField(message) {
      this.dropListField(message["path"])
    },

    isListKey(field) {
      return field.endsWith("List") || field.endsWith("Map");
    },

    _setupField(types, data, field) {
      let testField = types[field];
      const listField = this.isListKey(field);

      if (typeof testField === "string") {
        if (listField) {
          data[field] = [""];
        } else {
          data[field] = "";
        }
      } else {
        let subdata = {};
          if (listField) {
            data[field] = [subdata];
          } else {
            data[field] = subdata;
          }

          for (const [key, value] of Object.entries(testField)) {
            if (typeof value == "object") {
              this._setupField(testField, subdata, key)
            }
          }
        }
    },

    prepFieldName(field) {
      if (field.endsWith("List")) {
        return field.slice(0, -4)
      } else if (field.endsWith("Map")) {
        return field.slice(0, -3)
      } else if (field.endsWith("Id")) {
        return field.slice(0, -2) + "ID"
      } else {
        return field
      }
    },

    loadFieldDisplay(field) {
      if (typeof this.displayedFields[field] === "undefined") {
        if (field === "DatasetID") {
          this.displayedFields["DatasetID"] = "string";
        } else {
          this.displayedFields[field] = this.getPrimaryTree()[field];
        }
        this._setupField(this.displayedFields, this.queryData, field)
      }
      this.displayedOptions[field] = this.displayedOptions[field] ? false:true;
    },

    updateQueryData(msg) {
      const keySpec = msg['path'];
      const value = msg['value'];
      // let baseFields = this.displayedFields;
      let data = this.queryData;
      for (const k of keySpec.slice(0, -1)) {
        // baseFields = baseFields[k];
        data = data[k];
      }

      data[keySpec[keySpec.length - 1]] = value;
    },

    isNonEmptyValue(value) {
      if (value === null || typeof value === "undefined") return false;
      if (typeof value === "string") return value.trim().length > 0;
      if (typeof value === "object") return Object.keys(value).length > 0;
      return true;
    },

    prepQueryJSON(value) {
      if (Array.isArray(value)) {
        return value.map(item => this.prepQueryJSON(item)).filter(this.isNonEmptyValue);
      }
      if (value === null || typeof value !== "object") return value;
      const result = {};
      for (const [key, child] of Object.entries(value)) {
        // KindCase controls the editor; the chosen actual oneof field is the predicate.
        if (key === "KindCase") continue;
        const cleaned = this.prepQueryJSON(child);
        if (this.isNonEmptyValue(cleaned)) result[key] = cleaned;
      }
      return result;
    },

    getQuery() {
      return this.prepQueryJSON(this.queryData)
    },
    updateSearch() {
      this.$emit('updateSearch', this.getQuery())
    }
  },

  mounted() {
    try {
      this.displayedKeys = this.getKeys();
    } catch (error) {
      this.loadError = error.message;
    }
  }
}
</script>


<template lang="pug">

.search-options
  p(v-if='loadError' role='alert') {{loadError}}
  .search-segment(
    v-for='field in displayedKeys'
  )
    .options-title(
              @click='loadFieldDisplay(field)'
              :class='displayedOptions[field] ? "" : "closed"'
            ) {{prepFieldName(field)}}
            i.material-icons expand_less
    .options-container(
      v-if='displayedOptions[field]'
    )
      AdvancedSearchInput(
        :data='this.queryData'
        :field='field'
        :types='this.displayedFields'
        :labeled='false'
        :path='[field]'
        @updateValue='updateQueryData'
        @addField='handleAddField'
        @removeField='handleRemoveField'
      )

button(v-if='showSubmit' @click='updateSearch' :disabled='!!loadError') Search
      
</template>

<style lang="sass" scoped>
@import '@/styles/vars'
@import '@/styles/transition'
@import '@/styles/tabs'
.search-options
  width: 100%
  min-width: 0
  .search-segment
    .options-title
      font-size: 1.5rem
      font-weight: 700
      cursor: pointer
      padding: 0.5rem 1rem
      border-top-left-radius: 0.25rem
      border-top-right-radius: 0.25rem
      margin-top: 1rem
      color: white
      background-color: $bg-primary
      display: flex
      align-content: center
      justify-content: space-between
      width: 100%
      box-sizing: border-box
      transition: 0.25s
      i
        font-size: 2rem
        transition: 0.25s
      &.closed
        border-radius: 0.25rem
        i
          transform: rotate(180deg)
      &:first-child
        margin-top: 0
      &#searchParameters
        cursor: default
    .options-container
      background-color: white
      border-bottom-left-radius: 0.25rem
      border-bottom-right-radius: 0.25rem
      padding: 1rem
      margin-bottom: 1rem
      display: grid
      row-gap: 1rem
      border: 1px solid $medgrey
      .subtitle
        font-size: 1.25rem
        font-weight: 700
        margin-bottom: 0.5rem
      .options
        margin-left: 1rem
      button
        display: flex
        align-items: center
        i
          font-size: 1.1rem
      input, select
        font-size: 1rem
      .search-button
        grid-column: 1 / 2
        margin-top: 1rem
        button
          font-size: 1.2rem
          padding: 0.5rem 1rem
  #searchByReagent
    .reagent.options
      display: grid
      grid-template-columns: auto 1fr auto
      column-gap: 1rem
      row-gap: 0.5rem
      align-items: center
      .label
        font-size: 1.1rem
      #add-component, .copy
        grid-column: 1 / 3
      .field.long
        min-width: 250px
        input
          width: 95%
    .general.options
      display: grid
      grid-template-columns: auto 1fr
      column-gap: 1rem
      row-gap: 0.5rem
      input
        max-width: 15px
        text-align: center
      .slider-input
        display: flex
        column-gap: 0.5rem
        #similarity
          // width: 8rem
          max-width: 8rem
  #searchByReaction
    .slider-input
      display: grid
      grid-template-columns: 10rem 2.5rem 1fr
      column-gap: 0.5rem
      .value
        text-align: right
      &.multi
        grid-template-columns: 4rem 6rem 1fr
        align-items: center
  .suboptions-title
    font-size: 1.5rem
    font-weight: 700
    padding: 0.5rem 1rem
    border-top-left-radius: 0.25rem
    border-top-right-radius: 0.25rem
    margin-top: 1rem
    color: white
    background-color: $bg-primary
</style>
