var _slide = 0;
function carouselGo(n) {
  _slide = n;
  document.getElementById('carouselTrack').style.transform = 'translateX(-' + (n * 100) + '%)';
  document.getElementById('prevBtn').disabled = (n === 0);
  document.getElementById('nextBtn').disabled = (n === 1);
  document.querySelectorAll('.carousel-dot').forEach(function(d, i) {
    d.classList.toggle('active', i === n);
  });
}
function carouselPrev() { if (_slide > 0) carouselGo(_slide - 1); }
function carouselNext() { if (_slide < 1) carouselGo(_slide + 1); }
document.addEventListener('DOMContentLoaded', function() { carouselGo(0); });
