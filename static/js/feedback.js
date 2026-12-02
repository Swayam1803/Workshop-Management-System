/* Feedback form: make sure a star rating was chosen before submitting */
(function () {
  const form = document.getElementById('feedback-form');
  if (!form) return;
  form.addEventListener('submit', function (e) {
    if (!form.querySelector('input[name="rating"]:checked')) {
      e.preventDefault();
      alert('Please choose a star rating first.');
    }
  });
})();
