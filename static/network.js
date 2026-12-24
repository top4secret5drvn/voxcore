import { airMessage, setupAir } from "./atmos.js";
import { sync } from "./matter.js";
import { setBlock, resetBlocks } from "./chunks.js";
import { $, peers, state, toast } from "./state.js";
import { pos } from "./camera.js";

import { setMaterials } from "./editor.js";
let socket;
export function send(obj) {
  if (state.ready && socket?.readyState === WebSocket.OPEN)
    socket.send(JSON.stringify(obj));
}
export function connect() {
  state.ready = false;
  $("status").textContent = "● Подключение…";
  $("status").classList.add("off");
  socket = new WebSocket(
    `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`,
  );
  socket.onmessage = (e) => {
    const m = JSON.parse(e.data);
    sync(m);
    airMessage(m);
    if (m.type === "snapshot") {
      setMaterials(m.materials);
      state.limits = m.limits;
      $("mapName").textContent = m.atmos
        ? "Atmos Lab"
        : m.lab
          ? "Matter Lab"
          : m.large
            ? "Квартал"
            : "Станция «Ноль»";
      resetBlocks(m.blocks);
      peers.clear();
      for (const [id, p] of Object.entries(m.peers)) peers.set(id, p);
      state.revision = m.revision;
      state.count = m.count;
      state.peerDirty = true;
      state.ready = true;
      $("status").textContent = "● Сервер подключён";
      $("status").classList.remove("off");
      send({ type: "pose", p: pos });
    } else if (m.type === "edit") {
      if (m.revision !== state.revision + 1) {
        socket.close();
        return;
      }
      setBlock(m.p, m.material);
      state.revision = m.revision;
    } else if (m.type === "pose") {
      peers.set(m.id, m.p);
      state.peerDirty = true;
    } else if (m.type === "leave") {
      peers.delete(m.id);
      state.peerDirty = true;
      state.count = m.count;
    } else if (m.type === "count") {
      state.count = m.count;
    } else if (m.type === "error") {
      toast(m.message);
    }
  };
  socket.onclose = () => {
    state.ready = false;
    $("status").textContent = "● Нет связи — переподключение";
    $("status").classList.add("off");
    setTimeout(connect, 1500);
  };
  socket.onerror = () => socket.close();
}

setupAir(send);
