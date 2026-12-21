// Draws a pointer and an outline over the page so the visitor can follow what the guide does.
// Nothing here can be clicked, and nothing here changes the CRM's own elements.
(() => {
  if (window.__guide || window.top !== window) return;
  let pointer, outline, target, frame;

  const make = (styles) => {
    const element = document.createElement("div");
    Object.assign(element.style, { position: "fixed", pointerEvents: "none", zIndex: 2147483647, transition: "all .3s ease", opacity: 0, ...styles });
    document.body.append(element);
    return element;
  };

  const follow = () => {
    if (!target?.isConnected) {
      outline.style.opacity = 0;
      frame = null;
      return;
    }
    const box = target.getBoundingClientRect();
    Object.assign(outline.style, { left: `${box.left - 5}px`, top: `${box.top - 5}px`, width: `${box.width + 10}px`, height: `${box.height + 10}px`, opacity: 1 });
    Object.assign(pointer.style, { left: `${box.left + Math.min(box.width * 0.6, 160)}px`, top: `${box.top + box.height * 0.65}px`, opacity: 1 });
    frame = setTimeout(follow, 150);
  };

  window.__guide = {
    pointAt(element) {
      if (!pointer?.isConnected) {
        outline = make({ border: "3px solid #e8590c", borderRadius: "8px" });
        pointer = make({ width: "26px", height: "30px", background: "#e8590c", clipPath: "polygon(0 0, 0 82%, 24% 62%, 42% 100%, 60% 91%, 43% 55%, 74% 53%)" });
      }
      target = element;
      clearTimeout(frame);
      follow();
    },
  };
})();
